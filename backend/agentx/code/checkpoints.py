"""Checkpoints: snapshots of a project kept in a separate git store under data/, never in the project's own .git.

The project's branches, history, index and hooks are never touched, so this works the same for a folder that is not
a git repository at all. Restoring first snapshots the current state, so a restore can itself be undone.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agentx.code.gitcmd import GitError, git

# Folders that are rebuilt, huge, or someone else's: never snapshotted.
EXCLUDE = [".git/", "node_modules/", ".venv/", "venv/", "env/", "__pycache__/", ".mypy_cache/", ".pytest_cache/",
           ".ruff_cache/", "dist/", "build/", ".next/", ".nuxt/", ".turbo/", ".cache/", "target/", ".gradle/", ".idea/",
           "*.pyc", "*.log", ".DS_Store", "Thumbs.db"]
MAX_FILE = 5 * 1024 * 1024


@dataclass
class Checkpoint:
    id: str
    at: float
    label: str
    files: int
    added: int
    removed: int

    def to_dict(self) -> dict:
        return self.__dict__


class Checkpoints:
    def __init__(self, store: Path, project: Path) -> None:
        self.store, self.project = store, project

    async def _git(self, *args: str, check: bool = True, timeout: float = 180):
        return await git(*args, git_dir=str(self.store), work_tree=str(self.project), cwd=str(self.project),
                         check=check, timeout=timeout)

    async def ensure(self) -> None:
        if (self.store / "HEAD").exists():
            return
        self.store.parent.mkdir(parents=True, exist_ok=True)
        await git("init", "--quiet", "--bare", str(self.store))
        for k, v in (("core.bare", "false"), ("core.autocrlf", "false"), ("core.safecrlf", "false"),
                     ("user.name", "AgentX"), ("user.email", "agentx@localhost"), ("commit.gpgsign", "false"),
                     ("gc.auto", "0"), ("core.fsmonitor", "false")):
            await git("config", k, v, git_dir=str(self.store))
        (self.store / "info").mkdir(exist_ok=True)
        (self.store / "info" / "exclude").write_text("\n".join(EXCLUDE) + "\n", encoding="utf-8")

    async def _skip_big(self) -> None:
        """Keep huge files (datasets, videos, builds) out: they would bloat the store and slow every snapshot."""
        res = await self._git("ls-files", "--others", "--modified", "--exclude-standard", "-z", check=False)
        big = []
        for rel in filter(None, res.out.split("\0")):
            p = self.project / rel
            try:
                if p.is_file() and p.stat().st_size > MAX_FILE:
                    big.append(rel)
            except OSError:
                continue
        if big:
            exclude = self.store / "info" / "exclude"
            have = set(exclude.read_text(encoding="utf-8").splitlines())
            new = ["/" + b for b in big if "/" + b not in have]
            if new:
                with exclude.open("a", encoding="utf-8") as f:
                    f.write("\n".join(new) + "\n")

    async def head(self) -> str:
        res = await self._git("rev-parse", "--verify", "-q", "HEAD", check=False)
        return res.out.strip() if res.code == 0 else ""

    async def snapshot(self, label: str) -> Checkpoint | None:
        """Save the project as it is now. Returns None when nothing changed since the last checkpoint."""
        await self.ensure()
        await self._skip_big()
        await self._git("add", "-A", "--ignore-errors", ".", timeout=600)
        before = await self.head()
        if before:
            same = await self._git("diff", "--cached", "--quiet", "HEAD", check=False)
            if same.code == 0:
                return None
        await self._git("commit", "--quiet", "--no-verify", "-m", label[:200] or "Checkpoint", timeout=600)
        return (await self.list(1))[0]

    async def list(self, limit: int = 100) -> list[Checkpoint]:
        if not await self.head():
            return []
        res = await self._git("log", f"-n{limit}", "--format=@@%H\x1f%ct\x1f%s", "--shortstat")
        out: list[Checkpoint] = []
        for block in res.out.split("@@")[1:]:
            head, _, stat = block.partition("\n")
            sha, ct, label = head.split("\x1f", 2)
            nums = {"file": 0, "insertion": 0, "deletion": 0}
            for part in stat.strip().split(","):
                part = part.strip()
                for k in nums:
                    if k in part:
                        nums[k] = int(part.split()[0])
            out.append(Checkpoint(sha, float(ct), label.strip(), nums["file"], nums["insertion"], nums["deletion"]))
        return out

    async def changes(self, since: str) -> list[dict]:
        """Files that differ between a checkpoint and the project now."""
        await self._git("add", "-A", "--ignore-errors", ".", timeout=600)  # see new files too (index only, no commit)
        res = await self._git("diff", "--cached", "--numstat", "-z", "--no-renames", since)
        out = []
        status = await self._git("diff", "--cached", "--name-status", "-z", "--no-renames", since)
        parts = [p for p in status.out.split("\0") if p]
        kinds = {parts[i + 1]: parts[i] for i in range(0, len(parts) - 1, 2)}
        for row in filter(None, res.out.split("\0")):
            add, rem, path = row.split("\t", 2)
            out.append({"path": path, "status": {"A": "added", "D": "deleted"}.get(kinds.get(path, "M"), "modified"),
                        "added": int(add) if add.isdigit() else 0, "removed": int(rem) if rem.isdigit() else 0,
                        "binary": add == "-"})
        return out

    async def file_at(self, sha: str, path: str) -> str | None:
        res = await self._git("show", f"{sha}:{path}", check=False)
        return res.out if res.code == 0 else None

    async def restore(self, sha: str, paths: list[str] | None = None) -> Checkpoint | None:
        """Put files back as they were at a checkpoint (all of them, or only `paths`)."""
        if not (await self._git("cat-file", "-e", f"{sha}^{{commit}}", check=False)).code == 0:
            raise GitError("Không tìm thấy mốc này")
        safety = await self.snapshot(f"Trước khi khôi phục mốc {sha[:7]}")
        targets = ["."]
        if paths:  # a file that did not exist at the checkpoint is removed rather than restored
            targets = []
            for p in paths:
                if await self.file_at(sha, p) is None:
                    (self.project / p).unlink(missing_ok=True)
                    await self._git("rm", "--cached", "--quiet", "--ignore-unmatch", "--", p, check=False)
                else:
                    targets.append(p)
        if targets:
            # no-overlay: files that did not exist at the checkpoint are removed, so the project matches it exactly
            await self._git("restore", f"--source={sha}", "--staged", "--worktree", "--", *targets, timeout=600)
        return safety

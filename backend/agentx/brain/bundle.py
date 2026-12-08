"""Agents and teams as one file, to back up, move to another machine or hand to someone else.

The file is JSON: each agent's settings, prompt, lessons, avatar image and the skills it uses, and each team with
the agents it uses.
Exporting a team brings its members along, so the file always works on its own. Importing never overwrites by
accident: an agent or team whose slug is taken is added as a copy (``slug-2``) unless ``replace`` is asked for,
and teams are pointed at the copies.
"""
from __future__ import annotations

import base64
import mimetypes
import time
from typing import Any

from agentx.brain.knowledge import AgentStore, LessonStore, TeamStore, slugify
from agentx.brain.vault import Vault
from agentx.core.errors import AppError

FORMAT = "agentx-bundle"
VERSION = 1
IMAGE_MAX = 512 * 1024
SKILL_MAX = 2 * 1024 * 1024  # all files of one skill together
AGENT_KEYS = ("name", "role", "model", "color", "skills", "budget", "judge", "prompt")
TEAM_KEYS = ("name", "description", "lead", "members", "approve_plan", "parallel", "mode", "max_steps", "review",
             "notes")


def export(vault: Vault, agents: list[str] | None = None, teams: list[str] | None = None) -> dict[str, Any]:
    """Pick by slug; ``None`` means all of that kind. Members of the chosen teams are always included."""
    agent_store, team_store = AgentStore(vault), TeamStore(vault)
    team_rows = team_store.list() if teams is None else [team_store.get(s) for s in teams]
    wanted = [a["slug"] for a in agent_store.list()] if agents is None else list(agents)
    for t in team_rows:
        wanted += [m["agent"] for m in t["members"]]
    out_agents = []
    for slug in dict.fromkeys(wanted):
        try:
            a = agent_store.get(slug)
        except Exception:
            continue  # a team may name an agent that was deleted
        row = {"slug": slug, **{k: a[k] for k in AGENT_KEYS},
               "lessons": [{"text": x["text"], "source": x["source"], "date": x["date"]}
                           for x in LessonStore(vault, slug).list()]}
        row.update(_avatar_out(vault, a["avatar"]))
        out_agents.append(row)
    skill_slugs = dict.fromkeys(s for a in out_agents for s in a["skills"])
    return {"format": FORMAT, "version": VERSION, "exported_at": int(time.time()),
            "skills": [x for x in (_skill_out(vault, s) for s in skill_slugs) if x], "agents": out_agents, "teams": [{"slug": t["slug"], **{k: t[k] for k in TEAM_KEYS}} for t in team_rows]}


def _avatar_out(vault: Vault, avatar: str) -> dict[str, Any]:
    if "." not in avatar:  # an emoji, or nothing
        return {"avatar": avatar}
    try:
        p = vault.resolve(avatar)
        if p.is_file() and p.stat().st_size <= IMAGE_MAX:
            return {"avatar": avatar, "avatar_data": base64.b64encode(p.read_bytes()).decode()}
    except Exception:
        pass
    return {"avatar": ""}


def _skill_out(vault: Vault, slug: str) -> dict[str, Any] | None:
    base = vault.resolve(f"skills/{slug}")
    if not (base / "SKILL.md").is_file():
        return None
    files, size = {}, 0
    for p in sorted(base.rglob("*")):
        if p.is_file():
            size += p.stat().st_size
            if size > SKILL_MAX:
                break
            files[p.relative_to(base).as_posix()] = base64.b64encode(p.read_bytes()).decode()
    return {"slug": slug, "files": files}


def _skill_in(vault: Vault, skill: dict[str, Any], replace: bool) -> bool:
    slug = slugify(str(skill.get("slug") or ""))
    files = skill.get("files") if isinstance(skill.get("files"), dict) else {}
    if not slug or "SKILL.md" not in files or (vault.exists(f"skills/{slug}/SKILL.md") and not replace):
        return False
    for rel, data in files.items():
        parts = str(rel).replace("\\", "/").split("/")
        if any(x in ("", ".", "..") or ":" in x for x in parts):
            continue
        vault.write_bytes(f"skills/{slug}/" + "/".join(parts), base64.b64decode(data))
    return True


def _copy_name(name: str, slug: str, new: str) -> str:
    """A copy shows as "Name (2)" so it is told apart from the one already there."""
    return name if new == slug else f"{name} ({new.rsplit('-', 1)[-1]})"


def _free(slug: str, taken: set[str]) -> str:
    n = 2
    while f"{slug}-{n}" in taken:
        n += 1
    return f"{slug}-{n}"


def import_bundle(vault: Vault, data: Any, replace: bool = False) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise AppError("Tệp không phải bản xuất trợ lý của AgentX")
    if int(data.get("version") or 0) > VERSION:
        raise AppError("Tệp được xuất từ bản AgentX mới hơn, hãy cập nhật AgentX trước")
    agents = [a for a in data.get("agents") or [] if isinstance(a, dict) and str(a.get("name") or "").strip()]
    teams = [t for t in data.get("teams") or [] if isinstance(t, dict) and str(t.get("name") or "").strip()]
    if not agents and not teams:
        raise AppError("Tệp không có trợ lý hay đội nào")

    agent_store, team_store = AgentStore(vault), TeamStore(vault)
    taken = {a["slug"] for a in agent_store.list()}
    rename: dict[str, str] = {}
    added, replaced, skills_missing = [], [], set()
    skills_added = [s["slug"] for s in data.get("skills") or [] if isinstance(s, dict) and _skill_in(vault, s, replace)]
    have_skills = {p.parent.name for p in vault.resolve("skills").glob("*/SKILL.md")}
    for a in agents:
        slug = slugify(str(a.get("slug") or a["name"]))
        new = slug if replace or slug not in taken else _free(slug, taken)
        (replaced if replace and slug in taken else added).append(new)
        rename[str(a.get("slug") or slug)] = new
        taken.add(new)
        avatar = str(a.get("avatar") or "")
        if a.get("avatar_data") and "." in avatar:
            ext = (mimetypes.guess_extension(mimetypes.guess_type(avatar)[0] or "") or "." + avatar.rsplit(".", 1)[-1])
            avatar = f"agents/avatars/{new}{ext if ext != '.jpe' else '.jpg'}"
            try:
                vault.write_bytes(avatar, base64.b64decode(a["avatar_data"])[:IMAGE_MAX])
            except Exception:
                avatar = ""
        elif "." in avatar:
            avatar = ""
        agent_store.save({**{k: a.get(k) for k in AGENT_KEYS if a.get(k) is not None}, "slug": new, "avatar": avatar,
                          "name": _copy_name(str(a["name"]).strip(), slug, new)})
        skills_missing |= {s for s in a.get("skills") or [] if s not in have_skills}
        lessons = LessonStore(vault, new)
        if replace and vault.exists(lessons.rel):
            vault.delete(lessons.rel)
        for x in a.get("lessons") or []:
            if isinstance(x, dict) and x.get("text"):
                lessons.add(str(x["text"]), x.get("source") if x.get("source") in LessonStore.SOURCES else "owner")

    team_taken = {t["slug"] for t in team_store.list()}
    teams_added = []
    for t in teams:
        slug = slugify(str(t.get("slug") or t["name"]))
        new = slug if replace or slug not in team_taken else _free(slug, team_taken)
        team_taken.add(new)
        members = [{"agent": rename.get(str(m.get("agent")), str(m.get("agent"))), "duty": m.get("duty", "")}
                   for m in t.get("members") or [] if isinstance(m, dict)]
        lead = rename.get(str(t.get("lead") or ""), str(t.get("lead") or ""))
        team_store.save({**{k: t.get(k) for k in TEAM_KEYS if t.get(k) is not None}, "slug": new, "lead": lead,
                         "name": _copy_name(str(t["name"]).strip(), slug, new),
                         "members": members})
        teams_added.append(new)
    return {"agents": added, "replaced": replaced, "teams": teams_added, "skills": skills_added,
            "renamed": {k: v for k, v in rename.items() if k != v}, "skills_missing": sorted(skills_missing)}

"""Chat turns and one-shot agent runs.

``stream_turn`` serves the dashboard and channels; ``complete`` serves background work
(tasks, schedules, workflows, webhooks). Both share ``_execute`` so every path gets the same
prompt, tools, permission checks, usage accounting and error handling.

Long chats are compacted: messages older than the last ``KEEP_RECENT`` are folded into a running
summary on the background model, and the summary rides in the system prompt. CLI engines keep their
own session, so they only need the summary when a chat is restarted (edit-and-resend, model switch).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentx.brain.knowledge import AgentStore
from agentx.core.errors import NotFound
from agentx.engines.base import AgenticRequest, EngineError, Event, Message
from agentx.engines.providers import BY_ID, build_engine
from agentx.services.code import coding_prompt
from agentx.services import limits, routing
from agentx.services.plan import parse_claude
from agentx.services.plan_accounts import MAIN, split_resume, tag_resume
from agentx.services.prompt import build_system_prompt
from agentx.services.vision import load_images
from agentx.tools.registry import ToolContext

if TYPE_CHECKING:
    from agentx.container import Container

log = logging.getLogger(__name__)

HISTORY_MESSAGES = 40
HISTORY_CHARS = 60_000
REPEAT_LIMIT = 2          # the same tool with the same arguments, per turn
KEEP_RECENT = 12          # newest messages always sent word for word
MIN_CHUNK = 6             # fold older messages only when at least this many are waiting
SUMMARY_MAX = 6000
SEED_MESSAGES = 10        # visible history handed to a fresh CLI session
CLIP = 1500

COMPACT_PROMPT = """You keep the running summary of a long chat between an owner and their AI assistant.
Merge the previous summary with the new messages into ONE updated summary (max ~600 words, same language
as the chat). Keep: goals, decisions, facts, numbers, names, open questions, what was already done.
Drop greetings and repetition. Answer with the summary only.

Previous summary:
{summary}

New messages:
{log}"""

SUGGEST_PROMPT = """Guess the owner's NEXT message in this chat, written as the owner would type it
(short, max 15 words, same language). If nothing natural comes next, answer exactly NONE.

{log}"""


GROUP_TURN = """# Group chat
You are {name}, one of several AI assistants in a group chat with the owner. The other assistants here: {others}.
Answer only as {name}, from your own role and skills, in the language of the chat. Keep it focused and add
something new: do not repeat or summarise what another assistant already said. When you need another
assistant to answer or check something, write @<their id> in your reply. If you have nothing useful to add,
answer exactly [PASS].

# Conversation so far
{log}

# Your turn ({name})"""
GROUP_MAX_REPLIES = 6     # agent replies after one owner message
GROUP_PASS = "[PASS]"


def mentioned(text: str, agents: list[dict[str, Any]]) -> list[str]:
    """Agents called by @id or @name, in the order they appear."""
    low = text.lower()
    found = []
    for a in agents:
        keys = {a["slug"].lower(), a["name"].lower(), a["name"].lower().replace(" ", "")}
        pos = [low.find("@" + k) for k in keys if "@" + k in low]
        if pos:
            found.append((min(pos), a["slug"]))
    return [slug for _, slug in sorted(found)]


def group_log(messages: list[dict[str, Any]], names: dict[str, str], clip: int = CLIP) -> str:
    lines = []
    for m in messages:
        if not m["content"] or m["role"] not in ("user", "assistant"):
            continue
        who = "OWNER" if m["role"] == "user" else names.get((m["meta"] or {}).get("agent") or "", "ASSISTANT")
        lines.append(f"{who}: {m['content'][:clip]}")
    return "\n\n".join(lines)


def trim_history(messages: list[Message]) -> list[Message]:
    """Keep the newest messages within a character budget (API engines resend history)."""
    kept: list[Message] = []
    total = 0
    for m in reversed(messages[-HISTORY_MESSAGES:]):
        total += len(m.content)
        if total > HISTORY_CHARS and kept:
            kept.append(Message("user", "(Earlier messages were omitted to fit the context window.)"))
            break
        kept.append(m)
    return list(reversed(kept))


def transcript(messages: list[dict[str, Any]], clip: int = CLIP) -> str:
    names = {"user": "OWNER", "assistant": "ASSISTANT"}
    return "\n\n".join(f"{names.get(m['role'], m['role'])}: {m['content'][:clip]}" for m in messages if m["content"])


def run_title(prompt: str) -> str:
    """A one-line label for the Jobs tab: the first non-empty line, without markdown heading marks."""
    for line in prompt.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            # background prompts open with an English heading for the model; the owner reads Vietnamese
            line = re.sub(r"^Background task #(\d+):\s*", r"Nhiệm vụ #\1: ", line)
            line = re.sub(r"^Scheduled job:\s*", "Lịch: ", line)
            return line[:200]
    return ""


def is_cli(provider: str) -> bool:
    p = BY_ID.get(provider)
    return bool(p and p.kind == "cli")


VOICE_TURN = ("\n\n[Spoken by the owner and transcribed automatically, so words may be misheard. Your answer will be "
              "read aloud: reply in one to three short spoken sentences of plain text, with no markdown, lists, tables, "
              "code, links or cards. If you used tools, say the outcome briefly. If the request changes something "
              "outside this chat and the words look misheard, say what you heard and ask before acting.]")


class ChatService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._compacting: set[str] = set()

    # ---- model selection ---------------------------------------------------------------------
    def resolve_model(self, override: str | None = None, background: bool = False,
                      agent: dict[str, Any] | None = None) -> tuple[str, str]:
        """Returns (provider, model). Priority: explicit override > agent > settings."""
        spec = override or (agent or {}).get("model") or ""
        if spec and ":" in spec:
            provider, model = spec.split(":", 1)
            return provider, model
        key = "model.background" if background else "model.main"
        conf = self.c.settings.get(key) or self.c.settings.get("model.main")
        return conf["provider"], spec or conf.get("model", "")

    def _agent(self, vault, slug: str | None) -> dict[str, Any] | None:
        if not slug:
            return None
        try:
            return AgentStore(vault).get(slug)
        except NotFound:
            return None

    # ---- core loop ---------------------------------------------------------------------------
    async def _execute(self, *, brain: str, prompt: str, history: list[Message], agent_slug: str | None,
                       actor: str, source: str, mode: str, model_override: str | None = None,
                       background: bool = False, channel: str = "web", resume_id: str = "",
                       summary: str = "", images: list | None = None, seed: str = "",
                       use_tools: bool = True, system_override: str = "",
                       isolated: bool = False, project: dict | None = None, effort: str = "") -> AsyncIterator[Event]:
        vault = self.c.brains.get(brain)
        agent = self._agent(vault, agent_slug)
        provider, model = self.resolve_model(model_override, background, agent)
        yield {"type": "start", "provider": provider, "model": model, "agent": agent["name"] if agent else None}
        system = system_override or build_system_prompt(vault, self.c.settings.get("assistant_name"), agent, channel,
                                                        set(self.c.settings.get("skills.disabled") or []))
        if isolated:
            use_tools = False
        if summary:
            system += "\n\n# EARLIER IN THIS CHAT (summary of older messages)\n" + summary[:SUMMARY_MAX]
        usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        text_parts: list[str] = []
        images = images or []
        run_id, errors, finished = 0, [], False
        if agent:
            blocked = self.c.agent_service.check_budget(brain, agent)
            if blocked:
                yield {"type": "error", "message": blocked}
                yield {"type": "final", "text": "", "usage": usage, "provider": provider, "model": model}
                return
            run_id = self.c.agent_runs.start(brain, agent["slug"], "telegram" if channel == "telegram" else source,
                                             actor, run_title(prompt), provider, model)
            self.c.agent_service.changed(agent["slug"])
        try:
            engine = build_engine(provider, model, self.c.settings.get("providers") or {}, effort)
            if engine.agentic:
                cwd = Path(project["path"]) if project else vault.root
                if project:
                    system += coding_prompt(project, api_engine=False)
                if isolated:
                    cwd = self.c.config.data_dir / "bot-sandbox"
                    cwd.mkdir(parents=True, exist_ok=True)
                prefer, resume_sid = split_resume(resume_id)
                accounts = self.c.plan_accounts.order(provider, prefer) or [{"id": MAIN, "name": ""}]
                for n, acc in enumerate(accounts):
                    more = n + 1 < len(accounts)
                    if hasattr(engine, "env"):
                        engine.env = self.c.plan_accounts.env(provider, acc["id"]) if acc["id"] != MAIN else {}
                    rid = resume_sid if acc["id"] == prefer else ""  # a CLI session lives in its account's folder
                    # A fresh CLI session (no resume) would not know the chat so far: hand it the visible history.
                    full = prompt if rid or not seed else f"# Conversation so far\n{seed}\n\n# New message\n{prompt}"
                    req = AgenticRequest(prompt=full, system=system, cwd=str(cwd), isolated=isolated,
                                         mcp_url=self.c.hub_url if use_tools else "",
                                         mcp_token=self.c.hub_token_for(brain, mode) if use_tools else "",
                                         resume_id=rid, images=[i.abs_path for i in images],
                                         read_only=bool(project) and mode == "suggest")
                    # With another account to fall back on, the first words wait a moment: a plan that is used
                    # up answers with a short limit message, which must not reach the owner as the answer.
                    held: list[Event] = []
                    released = not more
                    limit_hit = ""
                    try:
                        async for ev in engine.run(req):
                            if ev["type"] == "plan_limits":
                                self.c.plan.record(parse_claude(ev["event"]))
                                continue
                            if ev["type"] == "usage":
                                for k in usage:
                                    usage[k] += ev.get(k, 0) or 0
                                continue
                            if ev["type"] == "session":
                                ev = {**ev, "engine_session_id": tag_resume(acc["id"], ev.get("engine_session_id", ""))}
                            if not released:
                                if ev["type"] == "text":
                                    held.append(ev)
                                    if sum(len(h["text"]) for h in held) <= 400:
                                        continue
                                elif ev["type"] == "error" and limits.is_limit_error(ev.get("message", "")):
                                    limit_hit = ev.get("message", "")
                                    continue
                                elif ev["type"] == "session":
                                    yield ev
                                    continue
                                released = True
                                for h in held:
                                    text_parts.append(h["text"])
                                    yield h
                                if ev["type"] == "text":
                                    continue  # it was the last one held
                                held = []
                            if ev["type"] == "error":
                                errors.append(ev.get("message", ""))
                            if ev["type"] == "text":
                                text_parts.append(ev["text"])
                            yield ev
                    except EngineError as exc:
                        if released or not more or not limits.is_limit_error(str(exc)):
                            raise
                        limit_hit = str(exc)
                    said = "".join(h["text"] for h in held)
                    if not released and more and (limit_hit or (said and limits.is_limit_error(said))):
                        until = limits.resume_at(limit_hit or said, self.c.plan.current())
                        self.c.plan_accounts.rest(provider, acc["id"], until)
                        nxt = accounts[n + 1]
                        log.info("plan account %s of %s hit its limit, trying %s", acc["id"], provider, nxt["id"])
                        self.c.notify("plan", f"{acc['name'] or acc['id']} hết hạn mức, chuyển sang {nxt['name']}",
                                      (limit_hit or said)[:300], "/models")
                        continue
                    if not released:
                        for h in held:
                            text_parts.append(h["text"])
                            yield h
                        if limit_hit:
                            errors.append(limit_hit)
                            yield {"type": "error", "message": limit_hit}
                    break
                self.c.plan.after_turn(provider)
            else:
                ctx = ToolContext(brain=brain, actor=actor, mode=mode,
                                  extra={"project_path": project["path"]} if project else {})
                if project:
                    system += coding_prompt(project, api_engine=True)
                specs = [t.spec() for t in self.c.tools.available(mode)
                         if project or t.group != "code"] if use_tools else []
                convo = trim_history(history) + [Message("user", prompt, images=images)]
                seen: dict[str, int] = {}
                for _round in range(self.c.config.max_tool_rounds):
                    step_text: list[str] = []
                    calls: list[dict[str, Any]] = []
                    async for ev in engine.step(system, convo, specs):
                        if ev["type"] == "text":
                            step_text.append(ev["text"])
                            text_parts.append(ev["text"])
                            yield ev
                        elif ev["type"] == "tool_call":
                            calls.append(ev)
                        elif ev["type"] == "usage":
                            usage["input_tokens"] += ev.get("input_tokens", 0)
                            usage["output_tokens"] += ev.get("output_tokens", 0)
                    convo.append(Message("assistant", "".join(step_text),
                                         tool_calls=[{"id": x["id"], "name": x["name"], "args": x["args"]} for x in calls]))
                    if not calls:
                        break
                    for call in calls:
                        yield {"type": "tool_call", "id": call["id"], "name": call["name"], "args": call["args"]}
                        key = call["name"] + json.dumps(call["args"], sort_keys=True, default=str)
                        seen[key] = seen.get(key, 0) + 1
                        if seen[key] > REPEAT_LIMIT:
                            ok, result = False, ("This exact call already ran several times with the same "
                                                 "arguments. Use the earlier result or change approach.")
                        else:
                            ok, result = await self.c.tools.call(ctx, call["name"], call["args"])
                        yield {"type": "tool_result", "id": call["id"], "name": call["name"], "ok": ok,
                               "result": result[:4000]}
                        convo.append(Message("tool", result, tool_call_id=call["id"], name=call["name"]))
                    if text_parts and not text_parts[-1].endswith("\n"):
                        text_parts.append("\n\n")
                        yield {"type": "text", "text": "\n\n"}
                else:
                    yield {"type": "text", "text": "\n\n_(Stopped: tool round limit reached.)_"}
            finished = True
        except EngineError as exc:
            errors.append(str(exc))
            yield {"type": "error", "message": str(exc)}
        except NotFound as exc:
            errors.append(exc.message)
            yield {"type": "error", "message": exc.message}
        finally:
            if usage["input_tokens"] or usage["output_tokens"]:
                self.c.usage.record(provider, model, source, int(usage["input_tokens"]), int(usage["output_tokens"]),
                                    float(usage["cost_usd"]))
            if run_id:
                # a run cut short (owner pressed stop, task cancelled) never reached ``finished``
                err = "; ".join(e for e in errors if e) or ("" if finished else "Đã dừng giữa chừng")
                self.c.agent_runs.finish(run_id, finished and not errors, err, usage)
                self.c.agent_service.changed(agent["slug"] if agent else None)
        yield {"type": "final", "text": "".join(text_parts).strip(), "usage": usage, "provider": provider,
               "model": model}

    # ---- dashboard / channel turn ------------------------------------------------------------
    async def stream_turn(self, session_id: str, text: str, mode: str = "auto", channel: str = "web",
                          attachments: list[str] | None = None, voice: bool = False) -> AsyncIterator[Event]:
        session = self.c.chat.get_session(session_id)
        if not session:
            yield {"type": "error", "message": "Không tìm thấy cuộc trò chuyện"}
            return
        if len(session.get("members") or []) >= 2:
            async for ev in self.group_turn(session, text, mode, channel, attachments or []):
                yield ev
            return
        attachments = attachments or []
        vault = self.c.brains.get(session["brain"])
        images, skipped = load_images(vault, attachments)
        others = [a for a in attachments if a not in {i.path for i in images}]
        past = self.c.chat.messages(session_id)
        prompt = text
        if others:
            prompt += ("\n\nAttached files in the brain (read them with the AgentX brain_read tool, which also "
                       "returns the text of PDF, Word, Excel and PowerPoint files): " + ", ".join(others))
        if skipped:
            prompt += "\n\n(Some images were not attached: " + "; ".join(skipped) + ")"
        if voice:
            prompt += VOICE_TURN  # in the prompt, not the system prompt: a resumed CLI session never re-reads that
        self.c.chat.add_message(session_id, "user", text, {"attachments": attachments, **({"voice": True} if voice else {})})
        if not session["title"]:
            self.c.chat.update_session(session_id, title=text.strip().splitlines()[0][:60] or "New chat")
        recent = past[session["compact_count"]:]
        history = [Message(m["role"], m["content"]) for m in recent if m["role"] in ("user", "assistant") and m["content"]]
        model_override, routed = session["model"], ""
        agent = self._agent(vault, session["agent"])
        conf = routing.clean(self.c.settings.get("model.routing"))
        if conf["enabled"] and not model_override and not (agent or {}).get("model"):
            routed = routing.classify(text, len(images), len(others), bool(session.get("project_id")))
            model_override = routing.pick(conf, routed) or None
        provider = self.resolve_model(model_override, False, agent)[0]
        resume = ""
        for m in reversed(past):
            if m["role"] == "assistant" and not (m["meta"] or {}).get("realtime"):  # spoken on a live call
                meta = m["meta"] or {}
                # a CLI session belongs to the folder it ran in: after binding or unbinding a project, start fresh.
                # It also belongs to its provider: a message routed to another provider starts fresh too.
                if meta.get("project") == session.get("project_id") and meta.get("provider", provider) == provider:
                    resume = meta.get("engine_session_id", "")
                break
        seed = transcript(recent[-SEED_MESSAGES:])  # used only when the CLI session cannot be resumed
        tools_used: list[dict[str, Any]] = []
        engine_session = ""
        final: Event = {}
        errors: list[str] = []
        project, before = await self._before_code_turn(session, text)
        async for ev in self._execute(brain=session["brain"], prompt=prompt, history=history,
                                      agent_slug=session["agent"], actor=f"chat:{session_id}", source="chat",
                                      mode=mode, model_override=model_override, channel=channel, resume_id=resume,
                                      effort=session.get("effort") or "",
                                      summary=session["compact_summary"] if not resume else "", images=images,
                                      seed=seed, project=project):
            if ev["type"] == "tool_call":
                tools_used.append({"id": ev["id"], "name": ev["name"], "args": ev["args"]})
            elif ev["type"] == "tool_result":
                for t in tools_used:
                    if t["id"] == ev["id"]:
                        t["ok"] = ev["ok"]
                        t["result"] = ev["result"][:1500]
            elif ev["type"] == "session":
                engine_session = ev["engine_session_id"]
            elif ev["type"] == "error":
                errors.append(ev["message"])
            elif ev["type"] == "final":
                final = ev
            elif ev["type"] == "start" and routed:
                ev = {**ev, "routed": routed}
            yield ev
        content = final.get("text", "")
        if errors and not content:
            content = "⚠️ " + "\n".join(errors)
        code = await self._after_code_turn(project, before)
        if code:
            yield {"type": "code_changes", **code}
        msg_id = self.c.chat.add_message(session_id, "assistant", content, {
            "tools": tools_used, "provider": final.get("provider"), "model": final.get("model"),
            "usage": final.get("usage"), "engine_session_id": engine_session, "error": bool(errors),
            **({"code": code} if code else {}), **({"project": project["id"]} if project else {}),
            **({"routed": routed} if routed else {}),
        })
        yield {"type": "saved", "message_id": msg_id}
        if not errors and not is_cli(final.get("provider") or ""):
            asyncio.get_running_loop().create_task(self.compact(session_id))

    # ---- group chat ---------------------------------------------------------------------------
    async def group_turn(self, session: dict[str, Any], text: str, mode: str, channel: str,
                         attachments: list[str]) -> AsyncIterator[Event]:
        """One owner message in a group chat: the called agents answer (all of them when nobody is called), each
        seeing what the others said; an agent may call another with @id. Each answer is its own message."""
        sid = session["id"]
        vault = self.c.brains.get(session["brain"])
        agents = [a for a in (self._agent(vault, s) for s in session["members"]) if a]
        names = {a["slug"]: a["name"] for a in agents}
        prompt_extra = ""
        if attachments:
            prompt_extra = "\n\n(Attached files in the brain, read them with brain_read: " + ", ".join(attachments) + ")"
        self.c.chat.add_message(sid, "user", text, {"attachments": attachments})
        if not session["title"]:
            self.c.chat.update_session(sid, title=text.strip().splitlines()[0][:60] or "Nhóm chat")
        queue = mentioned(text, agents) or [a["slug"] for a in agents]
        spoke: dict[str, int] = {}
        replies = 0
        while queue and replies < GROUP_MAX_REPLIES:
            slug = queue.pop(0)
            if spoke.get(slug, 0) >= 2:
                continue
            spoke[slug] = spoke.get(slug, 0) + 1
            others = "; ".join(f"{a['name']} (@{a['slug']}" + (f", {a['role']}" if a.get("role") else "") + ")"
                               for a in agents if a["slug"] != slug)
            log = group_log(self.c.chat.messages(sid)[-30:], names)
            prompt = GROUP_TURN.format(name=names[slug], others=others, log=log) + prompt_extra
            yield {"type": "agent_turn", "agent": slug, "name": names[slug]}
            tools_used: list[dict[str, Any]] = []
            final: Event = {}
            errors: list[str] = []
            async for ev in self._execute(brain=session["brain"], prompt=prompt, history=[], agent_slug=slug,
                                          actor=f"chat:{sid}", source="chat", mode=mode, channel=channel,
                                          effort=session.get("effort") or ""):
                if ev["type"] == "tool_call":
                    tools_used.append({"id": ev["id"], "name": ev["name"], "args": ev["args"]})
                elif ev["type"] == "tool_result":
                    for t in tools_used:
                        if t["id"] == ev["id"]:
                            t["ok"] = ev["ok"]
                            t["result"] = ev["result"][:1500]
                elif ev["type"] == "error":
                    errors.append(ev["message"])
                elif ev["type"] == "final":
                    final = ev
                yield ev
            content = (final.get("text") or "").strip()
            if errors and not content:
                content = "⚠️ " + "\n".join(errors)
            if not content or (GROUP_PASS in content and len(content) < 40):
                yield {"type": "agent_pass", "agent": slug}
                continue
            replies += 1
            msg_id = self.c.chat.add_message(sid, "assistant", content, {
                "agent": slug, "agent_name": names[slug], "tools": tools_used, "provider": final.get("provider"),
                "model": final.get("model"), "usage": final.get("usage"), "error": bool(errors)})
            yield {"type": "saved", "message_id": msg_id, "agent": slug}
            for other in mentioned(content, [a for a in agents if a["slug"] != slug]):
                if other not in queue:
                    queue.append(other)

    # ---- coding projects ---------------------------------------------------------------------
    async def _before_code_turn(self, session: dict[str, Any], text: str) -> tuple[dict | None, str]:
        """A chat bound to a project works in its folder; a checkpoint first makes the turn undoable."""
        pid = session.get("project_id")
        if not pid:
            return None, ""
        try:
            project = self.c.code.project(pid)
            if not Path(project["path"]).is_dir():
                return None, ""
            return project, await self.c.code.checkpoint(pid, "Trước lượt AI: " + text.strip().splitlines()[0][:120]
                                                         if text.strip() else "Trước lượt AI")
        except Exception as exc:  # a broken checkpoint store must not block the chat
            log.warning("checkpoint before turn failed: %s", exc)
            try:
                return self.c.code.project(pid), ""
            except Exception:
                return None, ""

    async def _after_code_turn(self, project: dict | None, before: str) -> dict[str, Any] | None:
        if not project or not before:
            return None
        try:
            changed = await self.c.code.checkpoints(project["id"]).changes(before)
        except Exception as exc:
            log.warning("listing turn changes failed: %s", exc)
            return None
        if not changed:
            return None
        self.c.bus.publish("code.checkpoint", {"project": project["id"]})
        return {"project": project["id"], "checkpoint": before, "files": changed[:200], "count": len(changed)}

    # ---- compaction --------------------------------------------------------------------------
    async def compact(self, session_id: str, keep: int = KEEP_RECENT, force: bool = False) -> dict[str, Any]:
        """Fold messages older than the newest ``keep`` into the running summary (background model, no tools)."""
        session = self.c.chat.get_session(session_id)
        if not session or session_id in self._compacting:
            return {"compacted": 0}
        msgs = self.c.chat.messages(session_id, limit=100_000)
        start, end = session["compact_count"], max(0, len(msgs) - keep)
        if end - start < (1 if force else MIN_CHUNK):
            return {"compacted": 0, "summary": session["compact_summary"]}
        self._compacting.add(session_id)
        try:
            prompt = COMPACT_PROMPT.format(summary=session["compact_summary"] or "(none)",
                                           log=transcript(msgs[start:end])[:40_000])
            ok, text = await self.complete(prompt, session["brain"], None, "compact", f"compact:{session_id}",
                                           mode="suggest", background=True, use_tools=False)
            if not ok or not text.strip():
                return {"compacted": 0, "error": text}
            self.c.chat.set_compaction(session_id, text.strip()[:SUMMARY_MAX], end)
            return {"compacted": end - start, "summary": text.strip()[:SUMMARY_MAX]}
        finally:
            self._compacting.discard(session_id)

    # ---- next-message suggestion -------------------------------------------------------------
    async def suggest_next(self, session_id: str) -> str:
        """A guess at the owner's next message, shown greyed in the empty box. Never sent on its own."""
        session = self.c.chat.get_session(session_id)
        msgs = self.c.chat.messages(session_id, limit=6) if session else []
        if not msgs or msgs[-1]["role"] != "assistant" or msgs[-1]["meta"].get("error"):
            return ""
        ok, text = await self.complete(SUGGEST_PROMPT.format(log=transcript(msgs, 800)), session["brain"], None,
                                       "suggest", f"suggest:{session_id}", mode="suggest", background=True,
                                       use_tools=False)
        line = (text or "").strip().strip('"“”').splitlines()[0].strip() if ok and text.strip() else ""
        if not line or line.upper().startswith("NONE") or len(line) > 160 or re.match(r"^(ASSISTANT|OWNER)\s*:", line):
            return ""
        return line

    # ---- background one-shot -----------------------------------------------------------------
    async def complete(self, prompt: str, brain: str, agent: str | None, source: str, actor: str,
                       mode: str = "auto", background: bool = False, use_tools: bool = True,
                       system_override: str = "") -> tuple[bool, str]:
        """Run one turn without a chat session. Real work (tasks, schedules, workflows) uses the main model;
        housekeeping such as self-learning passes ``background=True`` to use the cheaper background model.
        Any engine error fails the run, even if some text came first, so a broken model never lands in review.
        A background model that fails (not logged in, no key) falls back to the main model once, so a bad
        background choice does not quietly switch off suggestions, compaction and learning."""
        ok, text = await self._complete_once(prompt, brain, agent, source, actor, mode, background, use_tools,
                                             system_override)
        if not ok and background and self.resolve_model(None, True) != self.resolve_model(None, False):
            log.info("background model failed (%s); retrying on the main model", text[:200])
            ok, text = await self._complete_once(prompt, brain, agent, source, actor, mode, False, use_tools,
                                                 system_override)
        return ok, text

    async def answer_customer(self, system: str, prompt: str, brain: str, agent: str | None,
                              actor: str) -> tuple[bool, str]:
        """A reply to a customer: the bot's own system prompt (never the owner's memory), no tools, and on CLI
        engines an empty working folder with the owner's settings switched off. Uses the main model."""
        text, errors = "", []
        async for ev in self._execute(brain=brain, prompt=prompt, history=[], agent_slug=agent, actor=actor,
                                      source="customer", mode="suggest", channel="customer", use_tools=False,
                                      system_override=system, isolated=True):
            if ev["type"] == "error":
                errors.append(ev["message"])
            elif ev["type"] == "final":
                text = ev["text"]
        if errors:
            return False, "; ".join(errors)
        return True, text

    async def _complete_once(self, prompt: str, brain: str, agent: str | None, source: str, actor: str,
                             mode: str, background: bool, use_tools: bool,
                             system_override: str = "") -> tuple[bool, str]:
        text, errors = "", []
        async for ev in self._execute(brain=brain, prompt=prompt, history=[], agent_slug=agent, actor=actor,
                                      source=source, mode=mode, background=background, channel=source,
                                      use_tools=use_tools, system_override=system_override):
            if ev["type"] == "error":
                errors.append(ev["message"])
            elif ev["type"] == "final":
                text = ev["text"]
        if errors:
            return False, "; ".join(errors)
        return True, text

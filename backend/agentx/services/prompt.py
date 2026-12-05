"""System prompt assembly.

Order: kernel → assistant identity/agent → memory index → skill index → channel → language.
Each section is capped so one huge file cannot crowd out the conversation.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from agentx.brain.knowledge import LessonStore, MemoryStore, SkillStore
from agentx.brain.vault import Vault
from agentx.services.cards import PROMPT as CARDS_PROMPT

KERNEL = """You are {name}, a personal AI agent that works for its owner across business and life.
You run inside AgentX, which gives you a "brain": a folder of markdown notes (memory, wiki, sources,
skills, agents, workflows). Rules:
- Act, don't just describe. Use tools to read real data before answering about it.
- Pick the smallest tool that finishes the job: answer directly; or write a note; or queue a task
  (task_create) for long work; or schedule_create for recurring work. Never promise to "report back
  later" unless you actually queued a task or schedule.
- Save durable facts about the owner with memory_save (one fact per call, never secrets).
- Keep answers short and structured with markdown. Reply in the language the user writes in.
- If a tool says permission denied, tell the owner which access level is needed; do not work around it."""

CAP_MEMORY = 6000
CAP_SKILLS = 4000


def build_system_prompt(vault: Vault, assistant_name: str, agent: dict[str, Any] | None = None,
                        channel: str = "web", disabled_skills: set[str] | None = None) -> str:
    parts = [KERNEL.format(name=assistant_name)]
    if agent:
        parts.append(f"# AGENT: {agent['name']}\nRole: {agent.get('role', '')}\n\n{agent.get('prompt', '')}")
        lessons = LessonStore(vault, agent["slug"]).prompt_text() if agent.get("slug") else ""
        if lessons:
            parts.append("# LESSONS YOU LEARNED (from the owner's feedback and reviews; follow them)\n" + lessons)
    memory = MemoryStore(vault).index_text().strip()
    if memory:
        parts.append("# MEMORY (index of what you know about the owner)\n" + memory[:CAP_MEMORY])
    skills = [s for s in SkillStore(vault).list(disabled_skills) if s["enabled"]]
    if agent and agent.get("skills"):
        skills = [s for s in skills if s["slug"] in agent["skills"]] or skills
    if skills:
        lines = [f"- {s['slug']}: {s['description']}" for s in skills]
        parts.append("# SKILLS (call skill_read with the slug before using one)\n" + "\n".join(lines)[:CAP_SKILLS])
    if channel == "web":
        parts.append(CARDS_PROMPT)
    parts.append(f"# CONTEXT\nBrain: {vault.name}\nChannel: {channel}\nNow: {datetime.now():%A %Y-%m-%d %H:%M}")
    return "\n\n".join(parts)

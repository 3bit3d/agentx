"""Composition root: builds every service once and wires them together.

Routes receive the container through ``api.deps`` and never import each other, so each
feature stays a module that can be tested in isolation.
"""
from __future__ import annotations

import logging
import secrets
from typing import Any

from agentx.brain.vault import BrainRegistry
from agentx.core.config import Settings
from agentx.core.db import Database
from agentx.core.events import EventBus
from agentx.core.security import SecretBox, hash_token, new_token
from agentx.repositories.agent_repo import AgentRunRepo
from agentx.repositories.chat_repo import ChatRepo
from agentx.repositories.connections_repo import ConnectionsRepo
from agentx.repositories.customer_repo import CustomerRepo
from agentx.repositories.settings_repo import SettingsRepo
from agentx.services.pr_watch import PrWatch
from agentx.services.realtime_call import RealtimeCalls
from agentx.services.voice import VoiceService
from agentx.repositories.users_repo import UsersRepo
from agentx.repositories.work_repo import AuditRepo, InboxRepo, ScheduleRepo, TaskRepo, UsageRepo, WebhookRepo
from agentx.services.agents import AgentService
from agentx.services.approvals import Approvals
from agentx.services.background import LearnService, Scheduler, TaskDispatcher, WorkflowRunner
from agentx.services.backup import BrainBackup
from agentx.services.chat import ChatService
from agentx.services.improve import Improver
from agentx.services.code import CodeService
from agentx.services.plan import PlanMeters
from agentx.services.shares import ShareService
from agentx.services.watch import WatchService
from agentx.services.connections import ConnectionService
from agentx.services.customers import CustomerService
from agentx.plugins import PluginService
from agentx.services.learn_rounds import LearnRounds
from agentx.services.owner import OwnerChannels
from agentx.services.plan_accounts import PlanAccounts
from agentx.services.webpush import WebPush
from agentx.services.autopilot import Autopilot
from agentx.services.runs import RunManager
from agentx.services.teams import TeamService
from agentx.repositories.team_repo import TeamRunRepo
from agentx.services.telegram import TelegramChannel
from agentx.tools.builtin import register_builtin
from agentx.tools.code_tools import register_code_tools
from agentx.tools.registry import ToolRegistry

log = logging.getLogger("agentx")


class Container:
    def _cli_token(self) -> str:
        """A key for the ``agentx`` command on this machine, kept in the data folder next to the database: whoever
        can read it can already read everything AgentX stores. Accepted only from this machine."""
        path = self.config.data_dir / "cli-token"
        try:
            token = path.read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError):
            token = ""
        if len(token) < 32:
            token = secrets.token_urlsafe(32)
            path.write_text(token, encoding="ascii")
            try:
                path.chmod(0o600)
            except OSError:
                pass
        return token

    def __init__(self, config: Settings) -> None:
        self.config = config
        config.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(config.db_path)
        self.box = SecretBox(config.data_dir / ".secret_key")
        self.bus = EventBus()
        self.settings = SettingsRepo(self.db, self.box)
        self.users = UsersRepo(self.db, config.session_days, self.box)
        self.cli_token = self._cli_token()
        self.chat = ChatRepo(self.db)
        self.tasks = TaskRepo(self.db)
        self.schedules = ScheduleRepo(self.db)
        self.inbox = InboxRepo(self.db)
        self.usage = UsageRepo(self.db)
        self.webhooks = WebhookRepo(self.db)
        self.audit = AuditRepo(self.db)
        self.agent_runs = AgentRunRepo(self.db)
        self.agent_runs.mark_stale()
        self.team_runs = TeamRunRepo(self.db)
        self.team_runs.mark_interrupted()
        self.connections = ConnectionsRepo(self.db, self.box)
        self.customers = CustomerRepo(self.db, self.box)
        self.brains = BrainRegistry(config.brains_dir)
        if not self.brains.names():
            self.brains.create("Brain Default")
        for name in self.brains.names():
            self.brains.get(name).ensure_scaffold()
        if self.settings.get("active_brain") not in self.brains.names():
            self.settings.set("active_brain", self.brains.names()[0])

        self.tools = ToolRegistry(self.audit)
        self.tools.disabled = lambda: set(self.settings.get("tools.disabled") or [])
        register_builtin(self)
        register_code_tools(self)
        self.connection_service = ConnectionService(self)
        self.tools.add_provider(self.connection_service.tools)
        self.plugins = PluginService(self)
        self.tools.add_provider(self.plugins.tools)
        self.plugins.reload()

        self.runs = RunManager()
        self.chat_service = ChatService(self)
        self.approvals = Approvals(self)
        self.agent_service = AgentService(self)
        self.dispatcher = TaskDispatcher(self)
        self.scheduler = Scheduler(self)
        self.workflows = WorkflowRunner(self)
        self.teams = TeamService(self)
        self.voice = VoiceService(self)
        self.calls = RealtimeCalls(self)
        self.code = CodeService(self)
        self.pr_watch = PrWatch(self)
        self.plan = PlanMeters(self)
        self.watches = WatchService(self)
        self.shares = ShareService(self)
        self.backup = BrainBackup(self)
        self.improver = Improver(self)
        self.learner = LearnService(self)
        self.learn_rounds = LearnRounds(self)
        self.plan_accounts = PlanAccounts(self)
        self.webpush = WebPush(self)
        self.autopilot = Autopilot(self)
        self.telegram = TelegramChannel(self)
        self.customer_bots = CustomerService(self)
        self.owner = OwnerChannels(self)

        # The MCP hub lets CLI engines (Claude Code, Codex) call AgentX tools. Tokens are per run
        # mode so a CLI turn in "suggest" mode cannot reach write tools through the hub.
        self.hub_url = f"http://127.0.0.1:{config.port}/api/hub/mcp"
        self._hub_tokens: dict[str, dict[str, Any]] = {}

    def hub_token_for(self, brain: str, mode: str) -> str:
        token = new_token(24)
        self._hub_tokens[hash_token(token)] = {"brain": brain, "mode": mode}
        if len(self._hub_tokens) > 500:
            self._hub_tokens.pop(next(iter(self._hub_tokens)))
        return token

    def hub_scope(self, token: str) -> dict[str, Any] | None:
        return self._hub_tokens.get(hash_token(token))

    def notify(self, kind: str, title: str, body: str, link: str = "") -> None:
        item_id = self.inbox.add(kind, title, body, link)
        self.bus.publish("inbox", {"id": item_id, "kind": kind, "title": title, "link": link})

    async def push(self, kind: str, title: str, body: str, link: str = "") -> None:
        """Notification box, plus your chat apps (Telegram and the chats you marked as yourself): for things meant
        to reach you away from the screen. During quiet hours the chat apps get one summary afterwards."""
        self.notify(kind, title, body, link)
        await self.owner.push(kind, title, body)

"""SQLite access with versioned migrations.

One connection per call keeps the code safe across the asyncio loop and worker threads;
WAL mode lets readers and the single writer proceed together.
"""
from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

MIGRATIONS: list[str] = [
    # 1: core schema
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
        display_name TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
    );
    CREATE TABLE auth_sessions (
        token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at REAL NOT NULL, expires_at REAL NOT NULL
    );
    CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE chat_sessions (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, agent TEXT, model TEXT, brain TEXT NOT NULL,
        pinned INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL
    );
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
        role TEXT NOT NULL, content TEXT NOT NULL, meta TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL
    );
    CREATE INDEX ix_messages_session ON messages(session_id, id);
    CREATE VIRTUAL TABLE messages_fts USING fts5(content, content='messages', content_rowid='id');
    CREATE TRIGGER messages_ai AFTER INSERT ON messages BEGIN
        INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
    END;
    CREATE TRIGGER messages_ad AFTER DELETE ON messages BEGIN
        INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
    END;
    CREATE TABLE tasks (
        id INTEGER PRIMARY KEY, title TEXT NOT NULL, goal TEXT NOT NULL, status TEXT NOT NULL,
        priority TEXT NOT NULL DEFAULT 'normal', agent TEXT, result TEXT NOT NULL DEFAULT '',
        error TEXT NOT NULL DEFAULT '', brain TEXT NOT NULL, created_at REAL NOT NULL,
        started_at REAL, finished_at REAL
    );
    CREATE TABLE schedules (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, cron TEXT NOT NULL, prompt TEXT NOT NULL,
        agent TEXT, enabled INTEGER NOT NULL DEFAULT 1, brain TEXT NOT NULL,
        last_run_at REAL, next_run_at REAL, last_status TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
    );
    CREATE TABLE usage (
        id INTEGER PRIMARY KEY, day TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
        source TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,
        cost_usd REAL NOT NULL DEFAULT 0, created_at REAL NOT NULL
    );
    CREATE INDEX ix_usage_day ON usage(day);
    CREATE TABLE inbox (
        id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
        link TEXT NOT NULL DEFAULT '', read INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL
    );
    CREATE TABLE connections (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, template TEXT NOT NULL, url TEXT NOT NULL,
        headers TEXT NOT NULL DEFAULT '', perm TEXT NOT NULL DEFAULT 'readonly',
        enabled INTEGER NOT NULL DEFAULT 1, tools TEXT NOT NULL DEFAULT '[]',
        status TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
    );
    CREATE TABLE webhooks (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, token_hash TEXT NOT NULL, prompt TEXT NOT NULL,
        agent TEXT, enabled INTEGER NOT NULL DEFAULT 1, last_called_at REAL, created_at REAL NOT NULL
    );
    CREATE TABLE audit (
        id INTEGER PRIMARY KEY, actor TEXT NOT NULL, tool TEXT NOT NULL, args TEXT NOT NULL,
        ok INTEGER NOT NULL, created_at REAL NOT NULL
    );
    """,
    # 2: richer chat - pinned answers, reactions with reasons, and the running summary of long chats
    """
    ALTER TABLE messages ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE messages ADD COLUMN reaction TEXT;
    ALTER TABLE chat_sessions ADD COLUMN compact_summary TEXT NOT NULL DEFAULT '';
    ALTER TABLE chat_sessions ADD COLUMN compact_count INTEGER NOT NULL DEFAULT 0;
    """,
    # 3: agent management - one row per model run an agent made (chat, task, schedule, workflow, webhook),
    # with its cost and, for tasks, the judge's score
    """
    CREATE TABLE agent_runs (
        id INTEGER PRIMARY KEY, brain TEXT NOT NULL, agent TEXT NOT NULL, source TEXT NOT NULL,
        ref TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
        error TEXT NOT NULL DEFAULT '', provider TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',
        input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
        cost_usd REAL NOT NULL DEFAULT 0, score INTEGER, judge_note TEXT NOT NULL DEFAULT '',
        started_at REAL NOT NULL, finished_at REAL
    );
    CREATE INDEX ix_agent_runs_agent ON agent_runs(brain, agent, started_at);
    ALTER TABLE tasks ADD COLUMN score INTEGER;
    ALTER TABLE tasks ADD COLUMN judge_note TEXT NOT NULL DEFAULT '';
    ALTER TABLE tasks ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
    """,
    # 4: teams - one row per job given to a team, one row per step of its plan
    """
    CREATE TABLE team_runs (
        id INTEGER PRIMARY KEY, brain TEXT NOT NULL, team TEXT NOT NULL, team_name TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL, goal TEXT NOT NULL, status TEXT NOT NULL, result TEXT NOT NULL DEFAULT '',
        error TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL, started_at REAL, finished_at REAL
    );
    CREATE INDEX ix_team_runs_team ON team_runs(brain, team, id);
    CREATE TABLE team_steps (
        id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES team_runs(id) ON DELETE CASCADE,
        idx INTEGER NOT NULL, title TEXT NOT NULL, instructions TEXT NOT NULL, agent TEXT NOT NULL,
        after TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'pending', output TEXT NOT NULL DEFAULT '',
        error TEXT NOT NULL DEFAULT '', score INTEGER, review_note TEXT NOT NULL DEFAULT '',
        attempts INTEGER NOT NULL DEFAULT 0, started_at REAL, finished_at REAL
    );
    CREATE INDEX ix_team_steps_run ON team_steps(run_id, idx);
    """,
    # 5: customer inbox - bots that answer customers, the channel accounts they listen on, customers
    # (one person across channels), conversations and their messages
    """
    CREATE TABLE chatbots (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, brain TEXT NOT NULL, agent TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 0, config TEXT NOT NULL DEFAULT '{}',
        created_at REAL NOT NULL, updated_at REAL NOT NULL
    );
    CREATE TABLE channel_accounts (
        id INTEGER PRIMARY KEY, channel TEXT NOT NULL, name TEXT NOT NULL, bot_id INTEGER REFERENCES chatbots(id)
        ON DELETE SET NULL, enabled INTEGER NOT NULL DEFAULT 1, hook_key TEXT NOT NULL UNIQUE,
        secrets TEXT NOT NULL DEFAULT '{}', config TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL
    );
    CREATE TABLE customers (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', note TEXT NOT NULL DEFAULT '',
        profile TEXT NOT NULL DEFAULT '{}', profile_at REAL NOT NULL DEFAULT 0,
        created_at REAL NOT NULL, last_seen_at REAL NOT NULL
    );
    CREATE TABLE customer_ids (
        id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
        account_id INTEGER NOT NULL REFERENCES channel_accounts(id) ON DELETE CASCADE,
        external_user_id TEXT NOT NULL, display_name TEXT NOT NULL DEFAULT '',
        UNIQUE(account_id, external_user_id)
    );
    CREATE INDEX ix_customer_ids_customer ON customer_ids(customer_id);
    CREATE TABLE conversations (
        id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES channel_accounts(id) ON DELETE CASCADE,
        customer_id INTEGER NOT NULL REFERENCES customers(id), external_chat_id TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open', mode TEXT NOT NULL DEFAULT 'ai',
        draft TEXT NOT NULL DEFAULT '', unread INTEGER NOT NULL DEFAULT 0, last_at REAL NOT NULL,
        last_text TEXT NOT NULL DEFAULT '', last_sender TEXT NOT NULL DEFAULT '', last_customer_at REAL NOT NULL DEFAULT 0,
        human_until REAL NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', meta TEXT NOT NULL DEFAULT '{}',
        created_at REAL NOT NULL, UNIQUE(account_id, external_chat_id)
    );
    CREATE INDEX ix_conversations_last ON conversations(last_at);
    CREATE TABLE conv_messages (
        id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        sender TEXT NOT NULL, text TEXT NOT NULL, external_id TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'ok', error TEXT NOT NULL DEFAULT '', meta TEXT NOT NULL DEFAULT '{}',
        created_at REAL NOT NULL
    );
    CREATE INDEX ix_conv_messages_conv ON conv_messages(conversation_id, id);
    CREATE UNIQUE INDEX ux_conv_messages_ext ON conv_messages(conversation_id, external_id) WHERE external_id != '';
    """,
    # 6: coding workspace - folders registered as projects; a chat can be bound to one
    """
    CREATE TABLE projects (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL UNIQUE, origin TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL, opened_at REAL NOT NULL
    );
    ALTER TABLE chat_sessions ADD COLUMN project_id TEXT;
    """,
    # 7: two-step login for the owner account
    """
    ALTER TABLE users ADD COLUMN totp_secret TEXT NOT NULL DEFAULT '';
    ALTER TABLE users ADD COLUMN totp_last INTEGER NOT NULL DEFAULT -1;
    ALTER TABLE users ADD COLUMN backup_codes TEXT NOT NULL DEFAULT '[]';
    """,
    # 8: reminders (one-off and plain-text schedules), page watches, share links
    """
    ALTER TABLE schedules ADD COLUMN kind TEXT NOT NULL DEFAULT 'agent';
    ALTER TABLE schedules ADD COLUMN once INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE watches (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'change',
        target TEXT NOT NULL DEFAULT '', interval_min INTEGER NOT NULL DEFAULT 60, enabled INTEGER NOT NULL DEFAULT 1,
        last_text TEXT NOT NULL DEFAULT '', last_value REAL, last_checked_at REAL, next_check_at REAL NOT NULL DEFAULT 0,
        last_change_at REAL, last_status TEXT NOT NULL DEFAULT '', fails INTEGER NOT NULL DEFAULT 0,
        matched INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL
    );
    CREATE TABLE shares (
        token TEXT PRIMARY KEY, kind TEXT NOT NULL, source_id TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
        payload TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL, views INTEGER NOT NULL DEFAULT 0
    );
    """,
    # 9: self-improvement experiments
    """
    CREATE TABLE experiments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        brain TEXT NOT NULL,
        kind TEXT NOT NULL,
        target TEXT NOT NULL,
        goal TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'running',
        progress TEXT NOT NULL DEFAULT '',
        base_text TEXT NOT NULL,
        base_hash TEXT NOT NULL,
        candidate_text TEXT,
        change_note TEXT NOT NULL DEFAULT '',
        cases TEXT NOT NULL DEFAULT '[]',
        results TEXT NOT NULL DEFAULT '[]',
        base_score REAL,
        cand_score REAL,
        verdict TEXT NOT NULL DEFAULT '',
        error TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        finished_at REAL,
        applied_at REAL,
        reverted_at REAL
    );
    CREATE INDEX idx_experiments_target ON experiments(brain, kind, target, id);
    """,
    # how hard the model thinks in this chat ('' = the model's own default)
    """
    ALTER TABLE chat_sessions ADD COLUMN effort TEXT NOT NULL DEFAULT '';
    """,
    # MCP sign-in (OAuth): the client registration and tokens of a connection, encrypted
    """
    ALTER TABLE connections ADD COLUMN oauth TEXT NOT NULL DEFAULT '';
    """,
    # a task stopped by a plan limit waits in the queue until the limit resets
    """
    ALTER TABLE tasks ADD COLUMN run_after REAL;
    """,
    # one round of learning on its own (memories, a lesson): the files it changed, so it can be undone
    """
    CREATE TABLE learn_rounds (
        id INTEGER PRIMARY KEY, brain TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
        ref TEXT NOT NULL DEFAULT '', files TEXT NOT NULL DEFAULT '[]', created_at REAL NOT NULL, undone_at REAL
    );
    """,
    # a group chat: several agents answer in one conversation (comma-separated agent slugs)
    """
    ALTER TABLE chat_sessions ADD COLUMN members TEXT NOT NULL DEFAULT '';
    """,
]


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            with self._write_lock:
                yield conn
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _migrate(self) -> None:
        with self.connect() as c:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            for i, sql in enumerate(MIGRATIONS[version:], start=version + 1):
                c.executescript(sql)
                c.execute(f"PRAGMA user_version={i}")

    def query(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self.connect() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple | dict = ()) -> int:
        """Run a write; returns lastrowid (or rowcount when no row was inserted)."""
        with self.connect() as c:
            cur = c.execute(sql, params)
            return cur.lastrowid or cur.rowcount

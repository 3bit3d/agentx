"""Runtime configuration.

Three places hold data and they must never be mixed:
- the code tree (read only at runtime),
- ``data_dir``: runtime state (SQLite, encrypted settings, secret key),
- ``brains_dir``: one folder of markdown per brain, owned by the user.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTX_", env_file=str(ROOT_DIR / ".env"), extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8787
    data_dir: Path = ROOT_DIR / "data"
    brains_dir: Path = ROOT_DIR / "brains"
    frontend_dist: Path = ROOT_DIR / "frontend" / "dist"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    session_days: int = 30
    max_tool_rounds: int = 25
    background_workers: int = 2
    scheduler_tick_seconds: int = 30
    enable_background: bool = True
    # On a server (Docker, VPS): the first account can only be made by someone who knows this token, so a stranger
    # who finds a fresh install cannot claim it. Empty on a personal machine.
    setup_token: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "agentx.sqlite3"


@lru_cache
def get_settings() -> Settings:
    return Settings()

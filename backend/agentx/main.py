"""AgentX application factory.

Run: ``python -m agentx`` (or ``uvicorn agentx.main:create_app --factory``). Serves the API under /api and the
built dashboard (frontend/dist) at /.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import mimetypes
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from agentx.channels.zalo import verifier_html
from agentx.api.routes import auth, brain, chat, code, hub, improve, inbox, sharing, system, teams, voice, work
from agentx.container import Container
from agentx.core.config import Settings, get_settings
from agentx.code.gitcmd import GitError
from agentx.core.errors import AppError
from agentx.services.background import background_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
mimetypes.add_type("application/manifest+json", ".webmanifest")  # Windows registries often lack it


def create_app(config: Settings | None = None) -> FastAPI:
    config = config or get_settings()
    container = Container(config)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        jobs: list[asyncio.Task] = []
        if config.enable_background:
            container.tasks.recover_running()
            jobs.append(asyncio.create_task(background_loop(container)))
            jobs.append(asyncio.create_task(container.telegram.loop()))
            jobs.append(asyncio.create_task(container.customer_bots.supervise()))
        yield
        container.code.terminals.shutdown()
        for j in jobs:
            j.cancel()
        for j in jobs:
            with contextlib.suppress(asyncio.CancelledError):
                await j

    app = FastAPI(title="AgentX", version="1.0.0", lifespan=lifespan)
    app.state.container = container
    app.add_middleware(CORSMiddleware, allow_origins=config.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)

    @app.exception_handler(GitError)
    async def git_error(_: Request, exc: GitError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    for r in (auth.router, chat.router, brain.router, work.router, work.public, system.router, hub.router,
              teams.router, inbox.router, inbox.public, voice.router, voice.sockets, code.router, code.sockets, sharing.router, sharing.public, improve.router):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": app.version}

    @app.get("/zalo_verifier{code}.html", include_in_schema=False)
    def zalo_site_verification(code: str, request: Request):
        """Zalo checks a webhook domain by fetching this file; only codes saved on a Zalo OA channel answer."""
        c = request.app.state.container
        if not any(a["channel"] == "zalo_oa" and a["config"].get("site_code") == code for a in c.customers.accounts()):
            return PlainTextResponse("not found", status_code=404)
        return HTMLResponse(verifier_html(code))

    dist = config.frontend_dist
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            # never cache the page itself: after an update it must point at the new bundle
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


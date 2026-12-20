"""Chief 2 — app factory."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import app.skills.all  # noqa: F401  (registers every skill)
from app import scheduler
from app.config import check_session_secret, settings
from app.db import init_db
from app.routes import chat, connections, pages, proposals, system, voice, watchlist
from app.voice.style import install_hooks

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    install_hooks()
    if settings.fake_services:
        from app.demo.fakes import seed_fake_mode

        seed_fake_mode()
    scheduler.start()
    yield
    scheduler.stop()


def create_app() -> FastAPI:
    check_session_secret(settings)
    init_db()
    install_hooks()
    application = FastAPI(title="Chief — founder's chief of staff", lifespan=lifespan)
    application.add_middleware(SessionMiddleware, secret_key=settings.session_secret, same_site="lax",
                               https_only=settings.app_base_url.startswith("https://"), max_age=14 * 24 * 3600)
    application.mount("/static", StaticFiles(directory="app/static"), name="static")
    for router in (pages.router, proposals.router, watchlist.router, voice.router, connections.router, chat.router,
                   system.router):
        application.include_router(router)
    return application


app = create_app()

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import app.skills  # noqa: F401  (import for its side effect: registers all skills)
from app import memory
from app.agent.loop import run_chat
from app.auth.google_oauth import exchange_code, get_authorization_url, has_credentials
from app.db import get_conn, init_db
from app.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Personal AI Chief-of-Staff")
templates = Jinja2Templates(directory="app/templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    start_scheduler()


@app.on_event("shutdown")
def on_shutdown() -> None:
    stop_scheduler()


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "index.html", {"request": request, "connected": has_credentials()}
    )


@app.get("/auth/google/login")
def google_login() -> RedirectResponse:
    return RedirectResponse(get_authorization_url())


@app.get("/auth/google/callback")
def google_callback(request: Request) -> RedirectResponse:
    exchange_code(str(request.url))
    return RedirectResponse("/")


@app.get("/api/triage")
def list_triage(status: str = "pending") -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM triage_items WHERE status = ? ORDER BY created_at DESC",
            (status,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/triage/{item_id}/accept")
def accept_triage_item(item_id: int) -> dict:
    _set_triage_status(item_id, "actioned")
    return {"status": "actioned"}


@app.post("/api/triage/{item_id}/dismiss")
def dismiss_triage_item(item_id: int) -> dict:
    _set_triage_status(item_id, "dismissed")
    return {"status": "dismissed"}


def _set_triage_status(item_id: int, status: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE triage_items SET status = ? WHERE id = ?", (status, item_id))


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict:
    session_id = req.session_id or str(uuid.uuid4())
    reply = run_chat(session_id, req.message)
    return {"session_id": session_id, "reply": reply}


@app.get("/api/memory")
def list_memory() -> list[dict]:
    return memory.list_facts()


@app.delete("/api/memory/{fact_id}")
def delete_memory(fact_id: int) -> dict:
    memory.delete_fact(fact_id)
    return {"status": "deleted"}


@app.post("/api/memory/forget-all")
def forget_all_memory() -> dict:
    memory.forget_all()
    return {"status": "forgotten"}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}

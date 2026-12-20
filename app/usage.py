"""Usage ledger: every Token Factory call and every Tavily call is recorded,
so the UI can show honestly what runs on Nebius and what the web watcher costs."""
from __future__ import annotations

from datetime import datetime, timezone

from app.config import settings
from app.db import get_conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_model_call(role: str, model: str, prompt_tokens: int | None, completion_tokens: int | None,
                      latency_ms: int, ok: bool) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO model_calls (role, model, prompt_tokens, completion_tokens, latency_ms, ok, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (role, model, prompt_tokens, completion_tokens, latency_ms, int(ok), _now()),
        )


def record_tavily_call(kind: str, credits: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO tavily_calls (kind, credits_est, created_at) VALUES (?, ?, ?)", (kind, credits, _now())
        )


def tavily_credits_today() -> int:
    today = datetime.now(timezone.utc).date().isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(credits_est), 0) AS c FROM tavily_calls WHERE substr(created_at, 1, 10) = ?",
            (today,),
        ).fetchone()
    return int(row["c"])


def summary() -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT role, COUNT(*) AS n, COALESCE(SUM(prompt_tokens),0) AS p, COALESCE(SUM(completion_tokens),0) AS c,"
            " COALESCE(SUM(1 - ok), 0) AS errors FROM model_calls GROUP BY role"
        ).fetchall()
        tav = conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(credits_est),0) AS c FROM tavily_calls").fetchone()
    return {
        "calls": sum(r["n"] for r in rows),
        "errors": sum(r["errors"] for r in rows),
        "by_role": {r["role"]: r["n"] for r in rows},
        "prompt_tokens": sum(r["p"] for r in rows),
        "completion_tokens": sum(r["c"] for r in rows),
        "reasoner_model": settings.reasoner_model,
        "tavily_calls": tav["n"],
        "tavily_credits": tav["c"],
        "tavily_credits_today": tavily_credits_today(),
        "tavily_daily_cap": settings.tavily_daily_credit_cap,
    }

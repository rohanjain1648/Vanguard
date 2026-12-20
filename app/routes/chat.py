from __future__ import annotations

import threading
import time
import uuid
from collections import deque

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.agent.loop import run_chat
from app.auth.session import any_role
from app.config import settings

router = APIRouter()
_judge_calls: deque[float] = deque()
_lock = threading.Lock()


class ChatBody(BaseModel):
    session_id: str | None = None
    message: str


def _judge_allowed() -> bool:
    now = time.time()
    with _lock:
        while _judge_calls and now - _judge_calls[0] > 3600:
            _judge_calls.popleft()
        if len(_judge_calls) >= settings.judge_chat_per_hour:
            return False
        _judge_calls.append(now)
        return True


@router.post("/api/chat")
def chat(body: ChatBody, role: str = Depends(any_role)):
    if role == "judge" and not _judge_allowed():
        raise HTTPException(429, "Demo chat limit reached for this hour — try again later.")
    session_id = body.session_id or f"{role}:{uuid.uuid4()}"
    try:
        reply = run_chat(session_id, body.message[:4000], actor=role)
    except Exception as exc:  # noqa: BLE001 - shown inline in the chat
        raise HTTPException(502, f"Model call failed: {exc}")
    return {"session_id": session_id, "reply": reply}

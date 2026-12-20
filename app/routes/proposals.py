from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth.session import any_role
from app.proposals import executor, store

router = APIRouter(prefix="/api/proposals")


class ApproveBody(BaseModel):
    mode: Literal["draft", "send"] | None = None
    edited_arguments: dict | None = None
    edited_draft: str | None = None


class DismissBody(BaseModel):
    reason: str | None = None


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, "no such proposal")
    except executor.Conflict as exc:
        raise HTTPException(409, str(exc))


@router.get("")
def list_proposals(status: str = "pending", role: str = Depends(any_role)):
    return {"items": store.list(status=status), "counts": store.counts()}


@router.post("/{proposal_id}/approve")
def approve(proposal_id: int, body: ApproveBody, role: str = Depends(any_role)):
    return _guard(executor.approve, proposal_id, actor=role, mode=body.mode, edited_arguments=body.edited_arguments,
                  edited_draft=body.edited_draft)


@router.post("/{proposal_id}/retry")
def retry(proposal_id: int, role: str = Depends(any_role)):
    return _guard(executor.retry, proposal_id, actor=role)


@router.post("/{proposal_id}/dismiss")
def dismiss(proposal_id: int, body: DismissBody, role: str = Depends(any_role)):
    _guard(executor.dismiss, proposal_id, actor=role, reason=body.reason)
    return {"status": "dismissed"}

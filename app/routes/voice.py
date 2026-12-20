"""Voice API. Privacy: responses carry counts, scores and the style card —
never example text."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel

from app.auth.session import any_role, owner_only
from app.config import settings
from app.voice import dataset as ds
from app.voice import eval as veval
from app.voice import finetune, style

router = APIRouter(prefix="/api/voice")


class EvalBody(BaseModel):
    dataset: str | None = None
    candidates: list[str] = ["baseline", "style_card", "finetuned"]
    limit: int = 40


class DatasetBody(BaseModel):
    dataset: str | None = None


@router.get("")
def voice_overview(role: str = Depends(any_role)):
    names = sorted(set(ds.datasets()) | {settings.voice_dataset})
    return {"datasets": [style.summary(d) for d in names], "evals": veval.latest_results(),
            "models": [{k: m[k] for k in ("id", "dataset", "job_id", "base_model", "status", "fine_tuned_model",
                                          "created_at", "updated_at", "events")} for m in finetune.list_models()],
            "min_train_for_finetune": finetune.MIN_TRAIN, "default_dataset": settings.voice_dataset,
            "finetuned_served": bool(settings.voice_endpoint_model or settings.voice_eval_base_url)}


def _eval_job(dataset: str, candidates: list[str], limit: int) -> None:
    rows = veval.run_eval(dataset, candidates, limit=limit)
    veval.promote_if_better(dataset, rows)


@router.post("/eval", status_code=202)
def run_eval(body: EvalBody, tasks: BackgroundTasks, role: str = Depends(owner_only)):
    dataset = body.dataset or settings.voice_dataset
    if not ds.counts(dataset)["test"]:
        raise HTTPException(400, f"no held-out examples for {dataset} yet")
    tasks.add_task(_eval_job, dataset, body.candidates, min(body.limit, 100))
    return {"status": "started", "dataset": dataset}


@router.post("/finetune")
def start_finetune(body: DatasetBody, role: str = Depends(owner_only)):
    try:
        return {"job_id": finetune.start_job(body.dataset or settings.voice_dataset)}
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))


@router.post("/style-card")
def rebuild_style_card(body: DatasetBody, role: str = Depends(owner_only)):
    try:
        return {"version": style.build_style_card(body.dataset or settings.voice_dataset)}
    except ValueError as exc:
        raise HTTPException(400, str(exc))

"""Voice Level 2 — a fine-tuned personal writing model on Nebius Token Factory.

Train split only -> conversational JSONL (system = style card, user = the
message being answered, assistant = the founder's real reply) -> Files API ->
LoRA fine-tuning job. The scheduler polls job status. Serving the result is a
separate step (Token Factory endpoint, or vLLM on a Nebius AI Cloud GPU — see
scripts/gpu_eval/)."""
from __future__ import annotations

import json
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.db import get_conn
from app.voice import dataset as ds
from app.voice.style import current_style_card

logger = logging.getLogger("voice.finetune")
MIN_TRAIN = 150
TERMINAL = {"succeeded", "failed", "cancelled"}
DEFAULT_SYSTEM = "Reply to the message in the user's own voice. Output only the message body."


def training_messages(card_text: str | None, context: str) -> list[dict]:
    """The exact prompt format used for training AND for inference/eval."""
    system = DEFAULT_SYSTEM + (f"\n\nSTYLE CARD:\n{card_text}" if card_text else "")
    return [{"role": "system", "content": system}, {"role": "user", "content": context}]


def export_jsonl(dataset: str, path: str) -> int:
    card = current_style_card(dataset)
    train = ds.examples(dataset, "train")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for e in train:
            msgs = training_messages(card["text"] if card else None, e["context"]) + [
                {"role": "assistant", "content": e["reply"]}]
            fh.write(json.dumps({"messages": msgs}, ensure_ascii=False) + "\n")
    return len(train)


def _client():
    from app.agent.client import get_llm

    llm = get_llm()
    if not hasattr(llm, "raw"):
        raise RuntimeError("fine-tuning needs the real Token Factory client (fake services mode is on)")
    return llm.raw


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def start_job(dataset: str, client=None) -> str:
    n_train = ds.counts(dataset)["train"]
    if n_train < MIN_TRAIN:
        raise ValueError(f"need at least {MIN_TRAIN} training examples, have {n_train}")
    client = client or _client()
    with get_conn() as conn:
        version = conn.execute("SELECT COUNT(*) AS n FROM voice_models WHERE dataset = ?", (dataset,)).fetchone()["n"] + 1
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "train.jsonl"
        export_jsonl(dataset, str(path))
        with open(path, "rb") as fh:
            uploaded = client.files.create(file=fh, purpose="fine-tune")
    job = client.fine_tuning.jobs.create(
        model=settings.voice_base_model, training_file=uploaded.id, suffix=f"chief-voice-{version}",
        hyperparameters={"lora": True, "lora_r": 16, "lora_alpha": 16, "n_epochs": 3},
    )
    with get_conn() as conn:
        conn.execute("INSERT INTO voice_models (dataset, job_id, base_model, status, file_id, created_at, updated_at)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (dataset, job.id, settings.voice_base_model, job.status, uploaded.id, _now(), _now()))
    logger.info("started fine-tune job %s for %s (%d examples)", job.id, dataset, n_train)
    return job.id


def poll_jobs(client=None) -> int:
    with get_conn() as conn:
        rows = conn.execute("SELECT id, job_id, status FROM voice_models WHERE job_id IS NOT NULL").fetchall()
    open_rows = [r for r in rows if r["status"] not in TERMINAL]
    if not open_rows:
        return 0
    client = client or _client()
    updated = 0
    for r in open_rows:
        try:
            job = client.fine_tuning.jobs.retrieve(r["job_id"])
            events = client.fine_tuning.jobs.list_events(r["job_id"], limit=20)
        except Exception:  # noqa: BLE001
            logger.exception("polling job %s failed", r["job_id"])
            continue
        messages = [getattr(e, "message", str(e)) for e in getattr(events, "data", [])]
        with get_conn() as conn:
            conn.execute("UPDATE voice_models SET status = ?, fine_tuned_model = ?, events_json = ?, updated_at = ? WHERE id = ?",
                         (job.status, getattr(job, "fine_tuned_model", None), json.dumps(messages), _now(), r["id"]))
        updated += 1
    return updated


def list_models(dataset: str | None = None) -> list[dict]:
    with get_conn() as conn:
        if dataset:
            rows = conn.execute("SELECT * FROM voice_models WHERE dataset = ? ORDER BY id DESC", (dataset,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM voice_models ORDER BY id DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["events"] = json.loads(d.pop("events_json") or "[]")
        out.append(d)
    return out

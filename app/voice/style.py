"""Voice Level 1 — personalisation without training.

A style card (summarised from TRAIN examples only) plus the k most similar
past replies as examples. `compose_in_voice` rewrites a rough draft in the
founder's voice; when a fine-tuned voice model is configured and promoted,
it uses that instead (Level 2). `install_hooks()` wires this into proposals
(drafts) and the executor (approved/edited text becomes training data)."""
from __future__ import annotations

import logging
import random
from datetime import datetime, timezone

import numpy as np

from app.agent.client import get_llm
from app.agent.prompts import COMPOSE_SYSTEM, STYLE_CARD_SYSTEM
from app.config import settings
from app.db import get_conn, kv_get
from app.voice import dataset as ds

logger = logging.getLogger("voice")
REFRESH_EVERY = 20
K = 4


def build_style_card(dataset: str, sample: int = 40) -> int:
    train = ds.examples(dataset, "train")
    if not train:
        raise ValueError(f"no training examples for {dataset}")
    rng = random.Random(42)
    picked = rng.sample(train, min(sample, len(train)))
    shown = "\n\n".join(f"[{i + 1}] Replying to: {e['context'][:400]}\nTheir reply: {e['reply'][:800]}"
                        for i, e in enumerate(picked))
    card = get_llm().chat([{"role": "system", "content": STYLE_CARD_SYSTEM},
                           {"role": "user", "content": f"Examples:\n\n{shown}"}]).content or ""
    with get_conn() as conn:
        row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM voice_style_cards WHERE dataset = ?",
                           (dataset,)).fetchone()
        version = row["v"] + 1
        conn.execute("INSERT INTO voice_style_cards (dataset, version, text, n_examples, created_at) VALUES (?, ?, ?, ?, ?)",
                     (dataset, version, card.strip(), ds.counts(dataset)["total"], datetime.now(timezone.utc).isoformat()))
    return version


def current_style_card(dataset: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT version, text, n_examples, created_at FROM voice_style_cards WHERE dataset = ?"
                           " ORDER BY version DESC LIMIT 1", (dataset,)).fetchone()
    return dict(row) if row else None


def _vector(example: dict) -> np.ndarray:
    if example.get("embedding"):
        return np.frombuffer(example["embedding"], dtype=np.float32)
    vec = np.asarray(get_llm().embed(example["context"][:2000]), dtype=np.float32)
    with get_conn() as conn:
        conn.execute("UPDATE voice_examples SET embedding = ? WHERE id = ?", (vec.tobytes(), example["id"]))
    return vec


def retrieve(dataset: str, context: str, k: int = K) -> list[dict]:
    train = ds.examples(dataset, "train")
    if not train or not context:
        return []
    query = np.asarray(get_llm().embed(context[:2000]), dtype=np.float32)
    qn = np.linalg.norm(query) or 1e-8
    scored = []
    for e in train:
        v = _vector(e)
        scored.append((float(np.dot(query, v) / (qn * (np.linalg.norm(v) or 1e-8))), e))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [{"key": e["key"], "context": e["context"], "reply": e["reply"], "score": s} for s, e in scored[:k]]


def compose_messages(context: str | None, rough: str, card: dict | None, examples: list[dict]) -> list[dict]:
    system = COMPOSE_SYSTEM + (f"\n\nSTYLE CARD:\n{card['text']}" if card else "")
    shots = "\n\n".join(f"Example — replying to: {e['context'][:500]}\nThey wrote: {e['reply'][:800]}" for e in examples)
    user = (f"{shots}\n\n" if shots else "") + (
        f"Message being replied to:\n{(context or '(none)')[:3000]}\n\nRough draft to rewrite in their voice:\n{rough}")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def compose_in_voice(context: str | None, rough_draft: str, *, dataset: str | None = None) -> tuple[str, str]:
    dataset = dataset or settings.voice_dataset
    try:
        card = current_style_card(dataset)
        if settings.voice_endpoint_model and kv_get(f"voice_active:{dataset}") == "finetuned":
            msgs = compose_messages(context, rough_draft, card, [])
            text = get_llm().chat(msgs, role="voice").content
            return (text or rough_draft).strip(), f"finetuned:{settings.voice_endpoint_model}"
        examples = retrieve(dataset, context or rough_draft) if ds.counts(dataset)["train"] else []
        if not card and not examples:
            return rough_draft, "none"
        text = get_llm().chat(compose_messages(context, rough_draft, card, examples), role="reasoner").content
        return (text or rough_draft).strip(), (f"style:v{card['version']}" if card else "examples")
    except Exception:  # noqa: BLE001 - a voice failure must never lose the draft
        logger.exception("compose_in_voice failed; keeping rough draft")
        return rough_draft, "none"


def maybe_refresh_style_card(dataset: str) -> bool:
    total = ds.counts(dataset)["total"]
    card = current_style_card(dataset)
    baseline = card["n_examples"] if card else 0
    if total - baseline < REFRESH_EVERY or not ds.counts(dataset)["train"]:
        return False
    build_style_card(dataset)
    return True


def voice_hook(context: str | None, draft: str) -> tuple[str, str]:
    return compose_in_voice(context, draft)


def feedback_hook(context: str, text: str) -> None:
    ds.add_feedback_example(context, text)
    try:
        maybe_refresh_style_card(settings.voice_dataset)
    except Exception:  # noqa: BLE001
        logger.exception("style card refresh failed")


def install_hooks() -> None:
    from app.proposals import executor, store

    store.voice_hook = voice_hook
    executor.feedback_hook = feedback_hook


def summary(dataset: str) -> dict:
    """Public, privacy-safe view: counts and the style card only, never examples."""
    card = current_style_card(dataset)
    return {"dataset": dataset, "counts": ds.counts(dataset), "style_card": card,
            "active": kv_get(f"voice_active:{dataset}", "style_card")}

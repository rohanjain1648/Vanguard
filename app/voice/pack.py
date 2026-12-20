"""Voice pack: a portable JSON of one dataset's examples + latest style card,
used to move the founder's private voice data to the hosted VM by hand.
Never commit a pack (data/ is git-ignored)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.db import get_conn
from app.voice import dataset as ds
from app.voice.style import current_style_card


def export_pack(dataset: str, path: str) -> None:
    examples = ds.examples(dataset, "train") + ds.examples(dataset, "test")
    data = {"dataset": dataset, "exported_at": datetime.now(timezone.utc).isoformat(),
            "examples": [{"key": e["key"], "context": e["context"], "reply": e["reply"], "source": e["source"]}
                         for e in examples],
            "style_card": current_style_card(dataset)}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def import_pack(path: str, dataset: str | None = None) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    dataset = dataset or data["dataset"]
    by_source: dict[str, list] = {}
    for e in data["examples"]:
        by_source.setdefault(e.get("source", "pack"), []).append(e)
    added = sum(ds.add_examples(pairs, dataset=dataset, source=src) for src, pairs in by_source.items())
    card = data.get("style_card")
    if card and not current_style_card(dataset):
        with get_conn() as conn:
            conn.execute("INSERT INTO voice_style_cards (dataset, version, text, n_examples, created_at) VALUES (?, ?, ?, ?, ?)",
                         (dataset, card["version"], card["text"], card.get("n_examples", 0),
                          datetime.now(timezone.utc).isoformat()))
    return {"dataset": dataset, "added": added, **ds.counts(dataset)}

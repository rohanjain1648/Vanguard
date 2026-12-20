"""Voice evaluation on the held-out TEST split — the honest number behind the
voice-match chart.

Candidates: baseline (reasoner, no personalisation), style_card (Level 1),
finetuned (Level 2, served by vLLM on a Nebius GPU or a Token Factory
endpoint). Metrics per candidate: cosine similarity to the real reply, a blind
1-5 judge score from Nemotron, length ratio, sign-off match.
Private datasets (anything not 'enron:*') never have text in the report or DB.

  python -m app.voice.eval --dataset enron:mann-k --candidates baseline,style_card --report docs/voice-eval-report.md
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import re
import string
import uuid
from datetime import datetime, timezone

import numpy as np

from app.agent.client import get_llm, structured
from app.agent.prompts import EVAL_JUDGE_SYSTEM
from app.config import settings
from app.db import get_conn, kv_get, kv_set
from app.voice import dataset as ds
from app.voice.finetune import training_messages
from app.voice.style import compose_messages, current_style_card, retrieve

logger = logging.getLogger("voice.eval")
BASELINE_SYSTEM = "Write the reply the recipient of this message would send. Output only the message body."
WRITE_REPLY = "(no draft — write the reply they would send)"
JUDGE_SCHEMA = {"type": "object", "properties": {"scores": {"type": "array", "items": {
    "type": "object", "properties": {"letter": {"type": "string"}, "score": {"type": "number"}},
    "required": ["letter", "score"]}}}, "required": ["scores"]}


class CandidateUnavailable(Exception):
    pass


def is_public(dataset: str) -> bool:
    return dataset.startswith("enron:")


def _vllm_generate(messages: list[dict]) -> str:
    from openai import OpenAI

    c = OpenAI(base_url=settings.voice_eval_base_url, api_key="EMPTY", timeout=120)
    return c.chat.completions.create(model="chief-voice", messages=messages, max_tokens=600).choices[0].message.content or ""


def generate(candidate: str, context: str, dataset: str) -> str:
    card = current_style_card(dataset)
    if candidate == "baseline":
        return get_llm().chat([{"role": "system", "content": BASELINE_SYSTEM}, {"role": "user", "content": context}]).content or ""
    if candidate == "style_card":
        return get_llm().chat(compose_messages(context, WRITE_REPLY, card, retrieve(dataset, context))).content or ""
    if candidate == "finetuned":
        messages = training_messages(card["text"] if card else None, context)
        if settings.voice_eval_base_url:
            return _vllm_generate(messages)
        if settings.voice_endpoint_model:
            return get_llm().chat(messages, role="voice").content or ""
        raise CandidateUnavailable("no fine-tuned model served (set VOICE_EVAL_BASE_URL or NEBIUS_VOICE_ENDPOINT_MODEL)")
    raise ValueError(f"unknown candidate {candidate}")


def _cos(a: list[float], b: list[float]) -> float:
    va, vb = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    return float(np.dot(va, vb) / ((np.linalg.norm(va) or 1e-8) * (np.linalg.norm(vb) or 1e-8)))


def _last_line(text: str) -> str:
    lines = [l.strip() for l in (text or "").strip().splitlines() if l.strip()]
    return lines[-1].lower().strip(string.punctuation + " ") if lines else ""


def signoff_match(a: str, b: str) -> bool:
    la, lb = _last_line(a), _last_line(b)
    return bool(la) and (la == lb or re.split(r"\W+", la)[0] == re.split(r"\W+", lb)[0])


def _judge(context: str, real: str, card: dict | None, gens: dict[str, str], rng: random.Random) -> dict[str, float]:
    names = list(gens)
    rng.shuffle(names)
    letters = {string.ascii_uppercase[i]: n for i, n in enumerate(names)}
    payload = {"message": context[:3000], "real_reply": real[:3000], "style_card": (card or {}).get("text", ""),
               "candidates": {l: gens[n][:3000] for l, n in letters.items()}}
    out = structured([{"role": "system", "content": EVAL_JUDGE_SYSTEM},
                      {"role": "user", "content": json.dumps(payload)}], "candidate_scores", JUDGE_SCHEMA)
    scores = {letters[s["letter"]]: float(s["score"]) for s in out.get("scores", []) if s.get("letter") in letters}
    return scores


def run_eval(dataset: str, candidates: list[str], limit: int | None = 40, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    test = ds.examples(dataset, "test")
    if limit and len(test) > limit:
        test = rng.sample(test, limit)
    card = current_style_card(dataset)
    llm = get_llm()
    active = list(candidates)
    per: dict[str, list[dict]] = {c: [] for c in active}
    samples: dict[str, list[dict]] = {c: [] for c in active}
    for ex in test:
        gens = {}
        for cand in list(active):
            try:
                gens[cand] = generate(cand, ex["context"], dataset).strip()
            except CandidateUnavailable as exc:
                logger.info("skipping %s: %s", cand, exc)
                active.remove(cand)
        if not gens:
            break
        try:
            judged = _judge(ex["context"], ex["reply"], card, gens, rng)
        except Exception:  # noqa: BLE001
            logger.exception("judge failed; scoring this example without judge")
            judged = {}
        real_vec = llm.embed(ex["reply"])
        for cand, text in gens.items():
            per[cand].append({"cos": _cos(real_vec, llm.embed(text)), "judge": judged.get(cand),
                              "len": len(text) / max(len(ex["reply"]), 1), "signoff": signoff_match(text, ex["reply"])})
            if is_public(dataset) and len(samples[cand]) < 3:
                samples[cand].append({"message": ex["context"][:600], "real": ex["reply"][:600], "generated": text[:600]})
    run_id, now, rows = uuid.uuid4().hex[:12], datetime.now(timezone.utc).isoformat(), []
    for cand in active:
        scores = per[cand]
        if not scores:
            continue
        judges = [s["judge"] for s in scores if s["judge"] is not None]
        row = {"dataset": dataset, "run_id": run_id, "candidate": cand, "n": len(scores),
               "cosine_mean": round(float(np.mean([s["cos"] for s in scores])), 4),
               "judge_mean": round(float(np.mean(judges)), 3) if judges else None,
               "length_ratio_mean": round(float(np.mean([s["len"] for s in scores])), 3),
               "signoff_match_rate": round(float(np.mean([s["signoff"] for s in scores])), 3),
               "samples": samples[cand]}
        with get_conn() as conn:
            conn.execute("INSERT INTO voice_evals (dataset, run_id, candidate, n, cosine_mean, judge_mean, length_ratio_mean,"
                         " signoff_match_rate, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (dataset, run_id, cand, row["n"], row["cosine_mean"], row["judge_mean"], row["length_ratio_mean"],
                          row["signoff_match_rate"], json.dumps({"scores": [{k: s[k] for k in ("cos", "judge", "len", "signoff")}
                                                                             for s in scores],
                                                                  "samples": samples[cand]}), now))
        rows.append(row)
    return rows


def promote_if_better(dataset: str, rows: list[dict]) -> str | None:
    current = kv_get(f"voice_active:{dataset}", "style_card")
    by = {r["candidate"]: r for r in rows}
    cur = by.get(current)
    if not cur or cur.get("judge_mean") is None:
        return None
    promotable = {"style_card"} | ({"finetuned"} if settings.voice_endpoint_model else set())
    winners = [r for r in rows if r["candidate"] != current and r["candidate"] in promotable and r.get("judge_mean") is not None
               and r["judge_mean"] > cur["judge_mean"] and r["cosine_mean"] > cur["cosine_mean"]]
    if not winners:
        return None
    best = max(winners, key=lambda r: (r["judge_mean"], r["cosine_mean"]))["candidate"]
    kv_set(f"voice_active:{dataset}", best)
    return best


def latest_results() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("""SELECT e.dataset, e.run_id, e.candidate, e.n, e.cosine_mean, e.judge_mean, e.length_ratio_mean,
                                      e.signoff_match_rate, e.created_at
                               FROM voice_evals e JOIN (SELECT dataset, candidate, MAX(id) AS id FROM voice_evals
                                                        GROUP BY dataset, candidate) last ON last.id = e.id
                               ORDER BY e.dataset, e.candidate""").fetchall()
    return [dict(r) for r in rows]


def write_report(path: str, dataset_rows: dict[str, list[dict]]) -> None:
    lines = ["# Voice evaluation report", "",
             f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by `python -m app.voice.eval`. Held-out test split;",
             "judge = Nemotron 3.5 Super VL on Nebius Token Factory, blind and shuffled; cosine = embedding similarity to the real reply.",
             ""]
    for dataset, rows in dataset_rows.items():
        privacy = "public — reproducible" if is_public(dataset) else "private — aggregates only, no example text"
        lines += [f"## `{dataset}` ({privacy})", "",
                  "| candidate | n | judge (1–5) | cosine | length ratio | sign-off match |", "|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| {r['candidate']} | {r['n']} | {r['judge_mean']} | {r['cosine_mean']} | "
                         f"{r['length_ratio_mean']} | {r['signoff_match_rate']} |")
        if is_public(dataset):
            for r in rows:
                for s in r.get("samples", [])[:1]:
                    lines += ["", f"**{r['candidate']} example** — message: {s['message']!r}", "",
                              f"- real: {s['real']!r}", f"- generated: {s['generated']!r}"]
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main() -> int:
    from app.db import init_db

    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", action="append", required=True)
    ap.add_argument("--candidates", default="baseline,style_card,finetuned")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--report")
    ap.add_argument("--promote", action="store_true")
    args = ap.parse_args()
    init_db()
    results = {}
    for dataset in args.dataset:
        rows = run_eval(dataset, args.candidates.split(","), limit=args.limit)
        results[dataset] = rows
        for r in rows:
            print(f"{dataset:20} {r['candidate']:12} n={r['n']:3} judge={r['judge_mean']} cosine={r['cosine_mean']}")
        if args.promote:
            print("promoted:", promote_if_better(dataset, rows))
    if args.report:
        write_report(args.report, results)
        print("report written to", args.report)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())

"""Voice dataset: (message they replied to -> their reply) pairs.

Sources: a Google Takeout .mbox, the founder's own Gmail via Composio, the
public Enron corpus (scripts/build_enron_dataset.py), and approved/edited
proposals (feedback). Every pair is quote-stripped and PII-scrubbed, and its
train/test split is fixed by a hash of its key so test examples never leak
into prompts or fine-tuning data."""
from __future__ import annotations

import hashlib
import mailbox
import re
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parseaddr

from app.config import settings
from app.db import get_conn

MIN_REPLY, MAX_REPLY, MAX_CONTEXT = 20, 4000, 6000

_QUOTE_MARKERS = [
    re.compile(r"^\s*On .{3,200}wrote:\s*$", re.MULTILINE | re.DOTALL),
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\s*From:\s.+\n\s*Sent:\s.+$", re.MULTILINE),
    re.compile(r"^\s*-{2,}\s*Forwarded by .+$", re.MULTILINE),
    re.compile(r"^>", re.MULTILINE),
]
_HEADER_LINE = re.compile(r"^\s*(From|Sent|To|Cc|Subject|Date):.*$", re.MULTILINE | re.IGNORECASE)
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().\-]{7,}\d)(?!\w)")
_ADDRESS = re.compile(r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b\.?")


def split_reply(text: str) -> tuple[str, str]:
    """(the new reply, the quoted earlier message) — quoted part may be ''."""
    text = (text or "").replace("\r\n", "\n")
    cut = len(text)
    for marker in _QUOTE_MARKERS:
        m = marker.search(text)
        if m and m.start() < cut:
            cut = m.start()
    reply, quoted = text[:cut], text[cut:]
    sig = reply.find("\n-- \n")
    if sig != -1:
        reply = reply[:sig]
    quoted = "\n".join(line.lstrip("> ").rstrip() for line in quoted.splitlines())
    quoted = _HEADER_LINE.sub("", re.sub(r"^\s*On .{3,200}wrote:\s*$", "", quoted, flags=re.MULTILINE | re.DOTALL))
    quoted = re.sub(r"-{2,}\s*Original Message\s*-{2,}", "", quoted, flags=re.IGNORECASE)
    quoted, _ = split_reply(quoted.strip()) if _has_marker(quoted.strip()) else (quoted, "")
    return reply.strip(), quoted.strip()


def _has_marker(text: str) -> bool:
    return any(m.search(text) for m in _QUOTE_MARKERS)


def strip_quoted(text: str) -> str:
    return split_reply(text)[0]


def scrub_pii(text: str, keep: set[str] | frozenset[str] = frozenset()) -> str:
    keep_l = {k.lower() for k in keep}
    text = _EMAIL.sub(lambda m: m.group(0) if m.group(0).lower() in keep_l else "<email>", text or "")
    text = _PHONE.sub(lambda m: m.group(0) if sum(c.isdigit() for c in m.group(0)) < 9 else "<phone>", text)
    return _ADDRESS.sub("<address>", text)


def assign_split(key: str) -> str:
    return "test" if int(hashlib.sha1(key.encode()).hexdigest(), 16) % 5 == 0 else "train"


def _clean(text: str, owners: set[str], limit: int) -> str:
    return scrub_pii(re.sub(r"\n{3,}", "\n\n", text).strip(), keep=owners)[:limit]


def pairs_from_messages(messages: list[dict], owner_addresses: set[str]) -> list[dict]:
    owners = {a.lower() for a in owner_addresses}
    by_id = {m["id"]: m for m in messages if m.get("id")}
    by_thread: dict[str, list[dict]] = {}
    for m in messages:
        by_thread.setdefault(m.get("thread_id") or m["id"], []).append(m)
    pairs = []
    for m in messages:
        if m.get("from", "").lower() not in owners:
            continue
        reply, quoted = split_reply(m.get("text", ""))
        prev = by_id.get(m.get("in_reply_to") or "")
        if prev is None and not m.get("in_reply_to"):
            earlier = [x for x in by_thread.get(m.get("thread_id") or m["id"], [])
                       if x is not m and (x.get("date_iso") or "") < (m.get("date_iso") or "")]
            prev = earlier[-1] if earlier else None
        if prev is not None:
            if prev.get("from", "").lower() in owners:
                continue
            context = strip_quoted(prev.get("text", ""))
        else:
            context = quoted
        if not (MIN_REPLY <= len(reply) <= MAX_REPLY) or len(context) < 10:
            continue
        pairs.append({"context": _clean(context, owners, MAX_CONTEXT), "reply": _clean(reply, owners, MAX_REPLY),
                      "key": m["id"]})
    return pairs


def _decode(value) -> str:
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:  # noqa: BLE001
        return str(value or "")


def _plain_text(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                payload = part.get_payload(decode=True) or b""
                return payload.decode(part.get_content_charset() or "utf-8", "replace")
        return ""
    payload = msg.get_payload(decode=True) or b""
    return payload.decode(msg.get_content_charset() or "utf-8", "replace")


def message_from_email(msg) -> dict:
    mid = (msg.get("Message-ID") or "").strip()
    refs = (msg.get("References") or "").split()
    return {
        "id": mid,
        "thread_id": msg.get("X-GM-THRID") or (refs[0] if refs else mid),
        "from": parseaddr(_decode(msg.get("From")))[1].lower(),
        "to": [a.lower() for _, a in getaddresses([_decode(msg.get("To"))]) if a],
        "subject": _decode(msg.get("Subject")),
        "text": _plain_text(msg),
        "in_reply_to": (msg.get("In-Reply-To") or "").strip(),
        "date_iso": msg.get("Date") or "",
    }


def read_mbox(path: str) -> list[dict]:
    return [message_from_email(m) for m in mailbox.mbox(path) if m.get("Message-ID")]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_examples(pairs: list[dict], *, dataset: str, source: str) -> int:
    inserted = 0
    with get_conn() as conn:
        for p in pairs:
            key = str(p["key"])
            cur = conn.execute(
                "INSERT OR IGNORE INTO voice_examples (dataset, key, context, reply, source, split, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (dataset, key, p["context"], p["reply"], source, assign_split(f"{dataset}:{key}"), _now()),
            )
            inserted += cur.rowcount
    return inserted


def add_feedback_example(context: str, reply: str) -> None:
    key = "fb:" + hashlib.sha1(f"{context}\x00{reply}".encode()).hexdigest()
    pair = {"context": scrub_pii(context)[:MAX_CONTEXT], "reply": scrub_pii(reply)[:MAX_REPLY], "key": key}
    add_examples([pair], dataset=settings.voice_dataset, source="feedback")


def counts(dataset: str) -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT split, COUNT(*) AS n FROM voice_examples WHERE dataset = ? GROUP BY split",
                            (dataset,)).fetchall()
    c = {r["split"]: r["n"] for r in rows}
    return {"train": c.get("train", 0), "test": c.get("test", 0), "total": sum(c.values())}


def examples(dataset: str, split: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT id, key, context, reply, source, embedding FROM voice_examples"
                            " WHERE dataset = ? AND split = ? ORDER BY id", (dataset, split)).fetchall()
    return [dict(r) for r in rows]


def datasets() -> list[str]:
    with get_conn() as conn:
        return [r["dataset"] for r in conn.execute("SELECT DISTINCT dataset FROM voice_examples ORDER BY dataset")]

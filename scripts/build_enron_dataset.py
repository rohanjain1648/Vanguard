"""Build the public, reproducible voice benchmark from the Enron email corpus
(CMU release, public research dataset). Pairs each sender's reply with the
"Original Message" it quotes.

  python scripts/build_enron_dataset.py --senders kaminski-v,dasovich-j,mann-k
Downloads ~420 MB once into data/enron/ (git-ignored)."""
from __future__ import annotations

import argparse
import email
import sys
import tarfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import init_db  # noqa: E402
from app.voice import dataset as ds  # noqa: E402

URL = "https://www.cs.cmu.edu/~enron/enron_mail_20150507.tar.gz"
SENT_FOLDERS = ("sent", "sent_items", "_sent_mail")


def download(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest / "enron_mail_20150507.tar.gz"
    if not archive.exists():
        print(f"downloading {URL} …")
        urllib.request.urlretrieve(URL, archive)
    return archive


def sender_messages(archive: Path, sender: str, limit: int) -> list[dict]:
    out = []
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            parts = member.name.split("/")
            if not member.isfile() or len(parts) < 4 or parts[1] != sender or parts[2] not in SENT_FOLDERS:
                continue
            fh = tar.extractfile(member)
            if fh is None:
                continue
            msg = email.message_from_bytes(fh.read())
            m = ds.message_from_email(msg)
            m["in_reply_to"] = ""  # Enron replies quote the original inline
            if m["id"]:
                out.append(m)
            if len(out) >= limit * 4:
                break
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--senders", default="kaminski-v,dasovich-j,mann-k")
    ap.add_argument("--dest", default="data/enron")
    ap.add_argument("--limit", type=int, default=400)
    args = ap.parse_args()
    init_db()
    archive = download(Path(args.dest))
    for sender in [s.strip() for s in args.senders.split(",") if s.strip()]:
        msgs = sender_messages(archive, sender, args.limit)
        owners = {m["from"] for m in msgs if m["from"]}
        pairs = ds.pairs_from_messages(msgs, owners)[: args.limit]
        added = ds.add_examples(pairs, dataset=f"enron:{sender}", source="enron")
        print(f"enron:{sender}: {len(msgs)} sent messages -> {len(pairs)} pairs -> {added} new; {ds.counts(f'enron:{sender}')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

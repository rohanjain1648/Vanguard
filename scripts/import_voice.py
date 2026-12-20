"""Import YOUR sent mail as a private voice dataset. Prints counts only —
never message text. The data stays in data/ (git-ignored).

  python scripts/import_voice.py --mbox ~/Takeout/Mail/Sent.mbox --owner you@startup.io[,alias@x.com]
  python scripts/import_voice.py --composio --owner you@startup.io     # uses FOUNDER_USER_ID's Gmail
Then optionally:  python scripts/import_voice.py --export-pack data/voice_pack.json
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import init_db  # noqa: E402
from app.voice import dataset as ds  # noqa: E402


def _from_composio(limit: int) -> list[dict]:
    from app.integrations import composio_gw, normalize

    sent = normalize.emails(composio_gw.run("email.list_sent", {"max_results": limit}).data or {})
    messages, threads = list(sent), {m["thread_id"] for m in sent}
    for thread_id in list(threads)[:limit]:
        res = composio_gw.run("email.get_thread", {"thread_id": thread_id})
        if res.ok:
            messages += normalize.emails(res.data)
    unique = {m["id"]: m for m in messages}
    return list(unique.values())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mbox")
    ap.add_argument("--composio", action="store_true")
    ap.add_argument("--owner", help="your address(es), comma-separated")
    ap.add_argument("--dataset", default="rohan")
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--export-pack")
    args = ap.parse_args()
    init_db()
    if args.export_pack:
        from app.voice import pack

        pack.export_pack(args.dataset, args.export_pack)
        print(f"exported voice pack for '{args.dataset}' to {args.export_pack}: {ds.counts(args.dataset)}")
        return 0
    if not args.owner or not (args.mbox or args.composio):
        ap.error("give --owner and one of --mbox / --composio")
    owners = {a.strip().lower() for a in args.owner.split(",") if a.strip()}
    messages = ds.read_mbox(args.mbox) if args.mbox else _from_composio(args.limit)
    pairs = ds.pairs_from_messages(messages, owners)[: args.limit]
    added = ds.add_examples(pairs, dataset=args.dataset, source="sent_history")
    print(f"read {len(messages)} messages -> {len(pairs)} reply pairs -> {added} new examples")
    print(f"dataset '{args.dataset}': {ds.counts(args.dataset)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

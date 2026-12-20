"""Seed the demo: fictional customer emails (with a screenshot and a PDF
invoice) sent from a SECOND test Gmail account into the founder's TEST inbox,
one calendar invite, the watch targets, and the seeded proposals.

    python scripts/seed_demo.py            # does everything
    python scripts/seed_demo.py --no-send  # only the local reset

Needs COMPOSIO_API_KEY, FOUNDER_EMAIL, and a Gmail account connected in
Composio under DEMO_SENDER_USER_ID (connect it once from the Composio
dashboard). All companies and people in these emails are made up."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.db import init_db  # noqa: E402
from app.demo.reset import reset_demo  # noqa: E402
from app.demo.scenario import SEED_EMAILS  # noqa: E402

ASSETS = Path("data/demo_assets")


def make_assets() -> dict[str, Path]:
    from PIL import Image, ImageDraw

    ASSETS.mkdir(parents=True, exist_ok=True)
    shot = Image.new("RGB", (900, 520), "#f4f4f5")
    d = ImageDraw.Draw(shot)
    d.rectangle((0, 0, 900, 56), fill="#111827")
    d.text((24, 20), "acme-robotics.example / checkout", fill="white")
    d.text((60, 120), "Coupon WINTER20 applied", fill="#065f46")
    d.rectangle((60, 180, 840, 300), outline="#b91c1c", width=3)
    d.text((80, 210), "500 Internal Server Error", fill="#b91c1c")
    d.text((80, 250), "POST /api/checkout  —  request id 9f2c1e", fill="#374151")
    png = ASSETS / "checkout-error.png"
    shot.save(png)

    inv = Image.new("RGB", (850, 1100), "white")
    d = ImageDraw.Draw(inv)
    lines = ["Hostly Cloud (fictional)", "", "INVOICE #4471", "Issued: Dec 19   Due: Jan 3 (net-15)", "",
             "Managed hosting, December ........ $380.00", "Bandwidth overage .................. $32.00",
             "", "TOTAL DUE: $412.00", "", "Card on file ending 0000 has EXPIRED.",
             "Update your payment method to avoid service suspension."]
    for i, line in enumerate(lines):
        d.text((70, 90 + i * 34), line, fill="black")
    pdf = ASSETS / "invoice-4471.pdf"
    inv.save(pdf, "PDF")
    return {"checkout-error.png": png, "invoice-4471.pdf": pdf}


def send_emails(assets: dict[str, Path]) -> None:
    from app.integrations.composio_gw import ComposioGateway

    sender = ComposioGateway(settings.composio_api_key, settings.demo_sender_user_id)
    for mail in SEED_EMAILS:
        args = {"recipient_email": settings.founder_email, "subject": mail["subject"], "body": mail["body"]}
        attachment = mail.get("attachment")
        res = None
        if attachment:
            res = sender.execute("GMAIL_SEND_EMAIL", {**args, "attachment": str(assets[attachment].resolve())})
            if not res.ok:
                print(f"  attachment upload failed ({res.error}); sending without it — attach "
                      f"{assets[attachment]} by hand for the vision demo")
                res = None
        res = res or sender.execute("GMAIL_SEND_EMAIL", args)
        print(f"{'sent' if res.ok else 'FAILED'}: {mail['subject']}" + ("" if res.ok else f" — {res.error}"))


def create_invite() -> None:
    from app.integrations import composio_gw

    now = datetime.now(timezone.utc)
    thursday = now + timedelta(days=(3 - now.weekday()) % 7 or 7)
    start = thursday.replace(hour=10, minute=0, second=0, microsecond=0)
    res = composio_gw.run("calendar.create_event", {
        "title": "Northwind pilot check-in", "start_iso": start.isoformat(),
        "end_iso": (start + timedelta(minutes=30)).isoformat(),
        "attendees": ["priya@northwind.example"], "description": "Pilot pricing and timeline (demo event)."})
    print(f"{'created' if res.ok else 'FAILED'}: calendar invite" + ("" if res.ok else f" — {res.error}"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-send", action="store_true", help="skip emails and the calendar invite")
    args = parser.parse_args()
    init_db()
    if not args.no_send:
        missing = [n for n, v in (("COMPOSIO_API_KEY", settings.composio_api_key),
                                  ("FOUNDER_EMAIL", settings.founder_email)) if not v]
        if missing:
            print(f"Missing {', '.join(missing)}; run with --no-send for the local reset only.")
            return 1
        send_emails(make_assets())
        create_invite()
    print("reset:", reset_demo())
    return 0


if __name__ == "__main__":
    sys.exit(main())

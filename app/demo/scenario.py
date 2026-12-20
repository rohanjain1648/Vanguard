"""The seeded demo scenario for the hosted instance and the video.

Companies in seeded emails/proposals are FICTIONAL (Acme Robotics, Northwind
Labs, Hostly Cloud). Watch targets are real public companies so the world
watcher finds real, live news — nothing about real companies is fabricated."""
from __future__ import annotations

import os

from app.config import settings

DEMO_REPO = settings.github_watch_repos[0] if settings.github_watch_repos else "your-org/your-app"
DEMO_LINEAR_TEAM = os.environ.get("DEMO_LINEAR_TEAM_ID", "ENG")

WATCH_TARGETS = [
    {"name": "Stripe", "kind": "vendor"},
    {"name": "OpenAI", "kind": "vendor"},
    {"name": "Vercel", "kind": "vendor"},
    {"name": "Shopify", "kind": "prospect"},
    {"name": "Notion", "kind": "competitor"},
]

SEED_PROPOSALS = [
    {
        "source": "inbox", "kind": "action",
        "title": "Invoice from Hostly Cloud — $412.00 due Jan 3",
        "why": "The PDF attachment is a monthly hosting invoice, net-15, and says the card on file has expired.",
        "citations": [{"label": "Email: “Your Hostly invoice #4471” — billing@hostly.example"},
                      {"label": "Attachment: invoice-4471.pdf (page 1)"}],
        "action": "linear.create_issue",
        "arguments": {"team_id": DEMO_LINEAR_TEAM, "title": "Pay Hostly Cloud invoice #4471 ($412, due Jan 3)",
                      "description": "Card on file expired — update payment method before Jan 3 to avoid suspension."},
    },
    {
        "source": "inbox", "kind": "action",
        "title": "Acme Robotics: checkout fails with error 500 (screenshot)",
        "why": "Customer screenshot shows the checkout page returning HTTP 500 after applying a coupon code.",
        "citations": [{"label": "Email: “Checkout broken??” — dana@acme-robotics.example"},
                      {"label": "Attachment: checkout-error.png"}],
        "action": "github.create_issue",
        "arguments": {"repo": DEMO_REPO, "title": "Checkout returns 500 when a coupon code is applied",
                      "body": "Reported by Acme Robotics (Dana Kim). Screenshot shows HTTP 500 on /checkout after "
                              "applying coupon WINTER20. Repro: add any plan, apply coupon, click Pay."},
    },
    {
        "source": "inbox", "kind": "action",
        "title": "Reply to Priya (Northwind Labs) about pilot pricing",
        "why": "She asked for pilot pricing before their Thursday budget meeting; you haven't replied in 2 days.",
        "citations": [{"label": "Email: “Pilot pricing?” — priya@northwind.example"},
                      {"label": "Calendar: Northwind pilot check-in (Thu 10:00)"}],
        "action": "email.draft",
        "arguments": {"to": ["priya@northwind.example"], "subject": "Re: Pilot pricing?"},
        "draft_text": "Hi Priya — thanks for the nudge. For a 3-month pilot we'd do $1,500/month, cancel anytime, "
                      "and we'll set up the integration with your team in week one. Happy to walk through it "
                      "before Thursday if useful.\n\nCheers,\nRohan",
        "context_text": "Hi Rohan, could you send pilot pricing before our budget meeting on Thursday? Thanks, Priya",
    },
]

SEED_EMAILS = [  # sent into the founder's TEST inbox by scripts/seed_demo.py
    {"subject": "Pilot pricing?", "body": "Hi Rohan, could you send pilot pricing before our budget meeting on Thursday? Thanks, Priya"},
    {"subject": "Checkout broken??", "body": "Hey, our team can't check out — screenshot attached. Dana", "attachment": "checkout-error.png"},
    {"subject": "Your Hostly invoice #4471", "body": "Your invoice for December is attached.", "attachment": "invoice-4471.pdf"},
]

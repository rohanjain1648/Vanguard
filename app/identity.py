"""Who the founder is, as far as domain logic needs: their email domain, and
which domains are personal mail providers (never treated as companies)."""
from __future__ import annotations

from collections import Counter

from app.config import settings
from app.db import kv_get, kv_set

FREEMAIL = frozenset({"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com",
                      "icloud.com", "me.com", "proton.me", "protonmail.com", "aol.com", "gmx.com"})


def domain_of(address: str) -> str:
    return (address or "").rsplit("@", 1)[-1].lower().strip() if "@" in (address or "") else ""


def company_name(domain: str) -> str:
    label = domain.split(".")[0] if domain else ""
    return label.replace("-", " ").title()


def founder_domain() -> str | None:
    if settings.founder_email:
        return domain_of(settings.founder_email)
    return kv_get("founder_domain")


def learn_founder_domain(recipient_lists: list[list[str]]) -> str | None:
    """Infer the founder's domain as the most common recipient domain of their inbox."""
    if founder_domain():
        return founder_domain()
    counts = Counter(domain_of(a) for recipients in recipient_lists for a in recipients if domain_of(a))
    if not counts:
        return None
    domain = counts.most_common(1)[0][0]
    kv_set("founder_domain", domain)
    return domain


def is_external(address: str) -> bool:
    d = domain_of(address)
    return bool(d) and d != founder_domain() and d not in FREEMAIL

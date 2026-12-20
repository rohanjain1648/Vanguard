"""Suggest watch targets from the founder's own data (they confirm each one):
  frequent external email domains      -> customer
  external attendees on upcoming events -> prospect
  dependencies in watched repos         -> vendor"""
from __future__ import annotations

import base64
import json
import re
from collections import Counter

from app import identity
from app.config import settings
from app.integrations import composio_gw, normalize
from app.watchlist import store

VENDOR_MAP = {
    "stripe": "Stripe", "openai": "OpenAI", "@vercel": "Vercel", "vercel": "Vercel",
    "supabase": "Supabase", "twilio": "Twilio", "sentry": "Sentry", "posthog": "PostHog", "@clerk": "Clerk",
    "resend": "Resend", "@aws-sdk": "AWS", "boto3": "AWS", "firebase": "Firebase", "@google-cloud": "Google Cloud",
    "anthropic": "Anthropic", "@anthropic-ai": "Anthropic", "plaid": "Plaid", "shopify": "Shopify", "mongodb": "MongoDB",
    "pinecone": "Pinecone", "@planetscale": "PlanetScale", "neon": "Neon", "cloudflare": "Cloudflare",
    "datadog": "Datadog", "segment": "Segment", "algolia": "Algolia", "tavily": "Tavily", "composio": "Composio",
}
MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml")


def _ok(action: str, args: dict):
    res = composio_gw.run(action, args)
    return res.data if res.ok else None


def _decode_content(data) -> str:
    if not isinstance(data, dict):
        return ""
    inner = data.get("content") if isinstance(data.get("content"), dict) else data
    raw = inner.get("content") if isinstance(inner, dict) else None
    if not isinstance(raw, str):
        return ""
    if (inner.get("encoding") or "base64") == "base64":
        try:
            return base64.b64decode(raw).decode("utf-8", "replace")
        except ValueError:
            return raw
    return raw


def dependencies(path: str, text: str) -> set[str]:
    if not text:
        return set()
    if path == "package.json":
        try:
            pkg = json.loads(text)
        except json.JSONDecodeError:
            return set()
        return {k.lower() for sec in ("dependencies", "devDependencies") for k in (pkg.get(sec) or {})}
    names = re.findall(r"^\s*\"?([A-Za-z0-9_.\-@/]+)", text, re.MULTILINE)
    return {n.lower() for n in names if n and not n.startswith(("#", "["))}


def _vendor_for(dep: str) -> str | None:
    scope = dep.lstrip("@").split("/")[0]
    for key, vendor in VENDOR_MAP.items():
        bare = key.lstrip("@")
        if dep == key or scope == bare or dep.startswith(bare + "-") or (key.startswith("@") and dep.startswith(key)):
            return vendor
    return None


def suggest_targets() -> list[dict]:
    suggestions: dict[str, dict] = {}
    msgs = normalize.emails(_ok("email.list_recent", {"hours_back": 24 * 30, "max_results": 100}) or {})
    identity.learn_founder_domain([m["to"] for m in msgs])
    counts = Counter(identity.domain_of(m["from"]) for m in msgs if identity.is_external(m["from"]))
    for domain, n in counts.items():
        if n >= 2:
            name = identity.company_name(domain)
            suggestions.setdefault(name.lower(), {"name": name, "kind": "customer", "domains": [domain],
                                                  "reason": f"{n} emails from {domain} in the last 30 days"})
    events = normalize.events(_ok("calendar.list_events", {"hours_ahead": 24 * 14}) or {})
    for ev in events:
        for attendee in ev["attendees"]:
            if identity.is_external(attendee):
                domain = identity.domain_of(attendee)
                name = identity.company_name(domain)
                suggestions.setdefault(name.lower(), {"name": name, "kind": "prospect", "domains": [domain],
                                                      "reason": f"attending “{ev['title']}”"})
    for repo in settings.github_watch_repos:
        for path in MANIFESTS:
            for dep in dependencies(path, _decode_content(_ok("github.get_file", {"repo": repo, "path": path}))):
                vendor = _vendor_for(dep)
                if vendor:
                    suggestions.setdefault(vendor.lower(), {"name": vendor, "kind": "vendor", "domains": [],
                                                            "reason": f"{repo} depends on {dep}"})
    return list(suggestions.values())


def apply_suggestions() -> list[dict]:
    created = []
    for s in suggest_targets():
        tid = store.upsert_suggestion(s["name"], s["kind"], s["reason"], s.get("domains"))
        if tid:
            created.append({**s, "id": tid})
    return created

import io

import pypdfium2 as pdfium
import pytest

from app.agent import client
from app.config import settings
from app.integrations import vision
from app.integrations.tavily_gw import TavilyGateway
from tests.fakes import FakeLLM


class _StubTavily:
    def __init__(self):
        self.calls = []

    def search(self, query, **kw):
        self.calls.append(("search", query, kw))
        return {"results": [{"url": "https://x.com/a", "title": "A", "content": "c", "score": 0.9}]}

    def extract(self, urls, **kw):
        self.calls.append(("extract", urls, kw))
        return {"results": [{"url": u, "raw_content": "full " + u} for u in urls], "failed_results": []}


@pytest.fixture
def cap(monkeypatch):
    def _set(n):
        object.__setattr__(settings, "tavily_daily_credit_cap", n)
    yield _set
    object.__setattr__(settings, "tavily_daily_credit_cap", 40)


def test_search_returns_normalized_results():
    gw = TavilyGateway("k", client=_StubTavily())
    out = gw.search("Acme", topic="news", time_range="day")
    assert out == [{"url": "https://x.com/a", "title": "A", "content": "c", "score": 0.9}]


def test_budget_blocks_calls(cap):
    cap(2)
    stub = _StubTavily()
    gw = TavilyGateway("k", client=stub)
    gw.search("a")
    gw.search("b")
    assert gw.search("c") == []
    assert len(stub.calls) == 2
    assert gw.budget_left() == 0


def test_extract_credit_math():
    gw = TavilyGateway("k", client=_StubTavily())
    out = gw.extract([f"https://x.com/{i}" for i in range(7)])
    assert len(out) == 7
    assert gw.credits_used_today() == 2


def test_client_error_returns_empty():
    class Boom(_StubTavily):
        def search(self, query, **kw):
            raise RuntimeError("432 plan limit")
    assert TavilyGateway("k", client=Boom()).search("x") == []


def _pdf(pages: int) -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(200, 200)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_pdf_rendered_to_max_pages():
    images = vision.attachment_images(_pdf(5), "application/pdf")
    assert len(images) == vision.MAX_PDF_PAGES == 3
    assert images[0][1] == "image/png" and images[0][0][:4] == b"\x89PNG"


def test_unsupported_type_has_no_images():
    assert vision.attachment_images(b"hello", "text/plain") == []


def test_oversize_attachment_skipped():
    fake = FakeLLM()
    client.set_llm(fake)
    try:
        assert vision.describe_attachment(b"0" * (9 * 1024 * 1024), "image/png", "big.png") is None
    finally:
        client.set_llm(None)
    assert fake.calls == []


def test_describe_attachment_sends_image_parts():
    fake = FakeLLM(["Invoice from Vercel, $412 due Jan 3"])
    client.set_llm(fake)
    try:
        out = vision.describe_attachment(_pdf(1), "application/pdf", "invoice.pdf")
    finally:
        client.set_llm(None)
    assert "Vercel" in out
    content = fake.calls[0]["messages"][-1]["content"]
    assert any(part.get("type") == "image_url" for part in content)

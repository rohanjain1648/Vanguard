import hashlib

import numpy as np

from app import memory

_DIM = 256


def _bucket(word: str) -> int:
    # A stable hash (unlike builtin hash(), which is randomized per
    # process for strings) so bucket assignment is reproducible.
    digest = hashlib.md5(word.encode()).digest()
    return int.from_bytes(digest[:4], "big") % _DIM


def _fake_embed(text: str) -> list[float]:
    """Deterministic, keyword-overlap-based fake embedding — enough to
    make cosine similarity meaningful without hitting the network."""
    vec = np.zeros(_DIM, dtype=np.float32)
    for word in text.lower().split():
        vec[_bucket(word)] += 1.0
    norm = np.linalg.norm(vec)
    return (vec / norm if norm else vec).tolist()


def test_remember_and_search_ranks_relevant_fact_first(monkeypatch):
    monkeypatch.setattr(memory, "embed", _fake_embed)

    memory.remember_fact("no meetings before 10am please", source="manual")
    memory.remember_fact("always cc priya on client emails", source="manual")

    results = memory.search_memory("what time can meetings start", k=1)

    assert len(results) == 1
    assert "10am" in results[0]["text"]


def test_search_memory_with_no_facts_returns_empty(monkeypatch):
    monkeypatch.setattr(memory, "embed", _fake_embed)
    assert memory.search_memory("anything") == []


def test_delete_fact_removes_it(monkeypatch):
    monkeypatch.setattr(memory, "embed", _fake_embed)
    fact_id = memory.remember_fact("some fact", source="manual")
    memory.delete_fact(fact_id)
    assert memory.list_facts() == []


def test_forget_all_clears_facts_and_conversations(monkeypatch):
    monkeypatch.setattr(memory, "embed", _fake_embed)
    memory.remember_fact("some fact", source="manual")
    memory.add_message("session-1", "user", "hello")

    memory.forget_all()

    assert memory.list_facts() == []
    assert memory.get_recent_messages("session-1") == []


def test_conversation_history_round_trips_in_order(monkeypatch):
    monkeypatch.setattr(memory, "embed", _fake_embed)
    memory.add_message("session-1", "user", "hi")
    memory.add_message("session-1", "assistant", "hello there")

    history = memory.get_recent_messages("session-1", limit=10)

    assert [h["content"] for h in history] == ["hi", "hello there"]

import json
from types import SimpleNamespace

import pytest

from app.agent import client
from app.config import settings
from app.db import get_conn, kv_get, kv_set
from app.voice import dataset as ds
from app.voice import eval as veval
from app.voice import finetune
from tests.fakes import FakeLLM

SENTINEL = "ZEBRA-PRIVATE-PHRASE"


@pytest.fixture
def llm():
    fake = FakeLLM()
    client.set_llm(fake)
    yield fake
    client.set_llm(None)


def _seed(n, dataset="rohan", reply_extra=""):
    pairs = [{"context": f"Question {i} about the pilot", "reply": f"Hey — answer {i}. {reply_extra} Cheers, R", "key": f"k{i}"}
             for i in range(n)]
    ds.add_examples(pairs, dataset=dataset, source="sent_history")


def _judge_responder(record):
    content = json.dumps(record["messages"])
    if "candidates" in content and record.get("response_format"):
        letters = json.loads(record["messages"][-1]["content"])["candidates"].keys()
        return json.dumps({"scores": [{"letter": l, "score": 4} for l in letters]})
    return "Hey — generated. Cheers, R"


def test_export_jsonl_train_only_last_assistant(llm, tmp_path):
    _seed(40)
    path = tmp_path / "train.jsonl"
    n = finetune.export_jsonl("rohan", str(path))
    lines = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    assert n == len(lines) == ds.counts("rohan")["train"]
    assert all(l["messages"][-1]["role"] == "assistant" for l in lines)
    test_replies = {e["reply"] for e in ds.examples("rohan", "test")}
    assert not test_replies & {l["messages"][-1]["content"] for l in lines}


def test_start_job_refuses_small_dataset(llm):
    _seed(20)
    with pytest.raises(ValueError, match="150"):
        finetune.start_job("rohan", client=SimpleNamespace())


class _FakeOpenAI:
    def __init__(self):
        self.calls = []
        self.files = SimpleNamespace(create=self._file)
        self.fine_tuning = SimpleNamespace(jobs=SimpleNamespace(create=self._job, retrieve=self._retrieve,
                                                                list_events=self._events))

    def _file(self, file, purpose):
        self.calls.append(("file", purpose))
        return SimpleNamespace(id="file-1")

    def _job(self, **kw):
        self.calls.append(("job", kw))
        return SimpleNamespace(id="ftjob-1", status="validating_files")

    def _retrieve(self, job_id):
        return SimpleNamespace(id=job_id, status="succeeded", fine_tuned_model="me/qwen3-8b:chief-voice-1")

    def _events(self, job_id, limit=20):
        return SimpleNamespace(data=[SimpleNamespace(message="Training complete")])


def test_start_job_calls_files_then_jobs_and_poll_updates(llm):
    _seed(200)
    fake = _FakeOpenAI()
    job_id = finetune.start_job("rohan", client=fake)
    assert job_id == "ftjob-1"
    assert fake.calls[0] == ("file", "fine-tune")
    job_kw = fake.calls[1][1]
    assert job_kw["training_file"] == "file-1" and job_kw["model"] == settings.voice_base_model
    assert job_kw["hyperparameters"]["lora"] is True and job_kw["hyperparameters"]["lora_r"] == 16
    assert finetune.poll_jobs(client=fake) == 1
    m = finetune.list_models("rohan")[0]
    assert m["status"] == "succeeded" and m["fine_tuned_model"].endswith("chief-voice-1")
    assert finetune.poll_jobs(client=fake) == 0


def test_eval_skips_unavailable_finetuned(llm):
    _seed(60)
    llm.responder = _judge_responder
    rows = veval.run_eval("rohan", ["baseline", "style_card", "finetuned"], limit=5)
    assert {r["candidate"] for r in rows} == {"baseline", "style_card"}
    assert all(r["n"] > 0 and r["judge_mean"] == 4 for r in rows)


def test_eval_finetuned_via_vllm_url(llm, monkeypatch):
    _seed(60)
    llm.responder = _judge_responder
    object.__setattr__(settings, "voice_eval_base_url", "http://gpu:8000/v1")
    seen = []
    monkeypatch.setattr(veval, "_vllm_generate", lambda messages: seen.append(messages) or "Hey — vllm. Cheers, R")
    try:
        rows = veval.run_eval("rohan", ["finetuned"], limit=3)
    finally:
        object.__setattr__(settings, "voice_eval_base_url", None)
    assert rows[0]["candidate"] == "finetuned" and len(seen) == rows[0]["n"]


def test_promotion_requires_both_metrics():
    from app.config import settings

    object.__setattr__(settings, "voice_endpoint_model", "chief-voice-endpoint")  # finetuned is servable
    kv_set("voice_active:rohan", "style_card")
    rows = [{"candidate": "style_card", "judge_mean": 3.0, "cosine_mean": 0.8},
            {"candidate": "finetuned", "judge_mean": 3.5, "cosine_mean": 0.7}]
    assert veval.promote_if_better("rohan", rows) is None
    rows[1]["cosine_mean"] = 0.85
    assert veval.promote_if_better("rohan", rows) == "finetuned"
    assert kv_get("voice_active:rohan") == "finetuned"
    object.__setattr__(settings, "voice_endpoint_model", "")


def test_private_report_has_no_example_text(llm, tmp_path):
    _seed(60, dataset="rohan", reply_extra=SENTINEL)
    _seed(60, dataset="enron:mann-k", reply_extra="public words")
    llm.responder = _judge_responder
    report = {d: veval.run_eval(d, ["baseline", "style_card"], limit=4) for d in ("rohan", "enron:mann-k")}
    path = tmp_path / "report.md"
    veval.write_report(str(path), report)
    text = path.read_text(encoding="utf-8")
    assert SENTINEL not in text and "rohan" in text
    assert "public words" in text
    with get_conn() as conn:
        details = " ".join(r["details_json"] or "" for r in conn.execute("SELECT details_json FROM voice_evals"))
    assert SENTINEL not in details


def test_signoff_match():
    assert veval.signoff_match("Hi\nThanks\nCheers, R", "Hello\nCheers, R.")
    assert not veval.signoff_match("Hi\nBest,\nRohan", "Hello\nCheers, R")

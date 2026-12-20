# Chief — a chief of staff for solo founders

Chief reads your inbox, calendar, Slack and GitHub, watches the news about the companies you depend on, and turns what matters into proposals you approve with one click: a reply drafted in your own voice, a GitHub issue filed from a customer's screenshot, a Linear task from a PDF invoice, a briefing before a meeting with a prospect. It never acts on its own.

It runs on **Nebius**: every model call goes to **Nebius Token Factory** (NVIDIA Nemotron 3.5 Super VL for reasoning and vision, an open embedding model, and a LoRA fine-tune of your writing voice). It is hosted on **Nebius AI Cloud**. **Composio** connects the apps and **Tavily** watches the web.

> Built for the Nebius AI Builder Hackathon (2026–27). This is a significant rewrite of my v1 entry; see [what changed since v1](DEVPOST.md#what-changed-since-v1).

---

## Why

A solo founder is the whole company's inbox. The expensive misses aren't the emails you read. They're the vendor price change you never saw, the customer whose screenshot sat unread, and the reply that went out sounding like a bot. Chief does three things a good chief of staff would:

1. **Reads everything, including attachments.** Nemotron 3.5 Super VL reads screenshots and PDF invoices, not just the email body.
2. **Watches the world relative to your commitments.** A news story about your payment provider only reaches you if it touches an open thread, an upcoming meeting or an open issue. It arrives with the action already drafted.
3. **Writes like you, and proves it.** Drafts are rewritten in your voice. Each voice version is scored blind on held-out replies before it goes live.

## Try it in 60 seconds (no keys)

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
CHIEF_FAKE_SERVICES=1 OWNER_PASSWORD=try-me SESSION_SECRET=dev uvicorn app.main:app
```

Open http://localhost:8000 and sign in with `try-me`. Fake services mode swaps in in-process fakes for Token Factory, Composio and Tavily, with a fictional demo inbox. You can approve proposals, run a voice evaluation on a synthetic dataset and look around. Nothing leaves your machine. Fake mode keeps its data in `data/fake.db`, so none of it ever mixes with your real database.

## How it works

```mermaid
flowchart LR
  subgraph Sources
    G[Gmail + attachments]:::c
    C[Calendar]:::c
    S[Slack]:::c
    H[GitHub]:::c
    W[Tavily news + extract]:::t
  end
  subgraph Chief["Chief (FastAPI on Nebius AI Cloud)"]
    SW[Sweeps: inbox 15 min, world 3 h, briefs 30 min]
    AG["Agent loop<br/>read + propose skills only"]
    V["Voice<br/>style card, retrieval, LoRA"]
    Q[(Proposals<br/>SQLite)]
    X[Executor<br/>runs only after approval]
  end
  TF["Nebius Token Factory<br/>Nemotron 3.5 Super VL · embeddings · fine-tuning"]:::n
  UI[You: Today queue]
  G & C & S & H --> SW
  W --> SW
  SW --> AG --> Q
  AG <--> TF
  V <--> TF
  Q --> V --> Q
  Q --> UI -->|approve / edit| X -->|Composio write| G & C & S & H
  X -->|Linear issue| L[Linear]:::c
  classDef n fill:#E6EAF8,stroke:#2440B8;
  classDef c fill:#F0E0CC,stroke:#999;
  classDef t fill:#D5E3D8,stroke:#999;
```

**The safety line is architectural.** The model only gets two kinds of tools: *read* (list emails, read an attachment, search the web) and *propose* (create a proposal). Writes happen in one place, [app/proposals/executor.py](app/proposals/executor.py), after a person clicks approve. Every write goes through a small catalogue of allowed actions ([app/integrations/catalog.py](app/integrations/catalog.py)) that validates arguments and shows a preview first. Email defaults to *Save as draft*.

### Where each sponsor technology is used

| | What Chief uses it for | Code |
|---|---|---|
| **Nebius Token Factory** | Chat reasoning and tool calls, structured judgements, vision on attachments, embeddings for memory and voice retrieval, the blind evaluation judge, and **LoRA fine-tuning** of the founder's voice (`/v1/files` + `/v1/fine_tuning/jobs`) | [app/agent/client.py](app/agent/client.py), [app/voice/finetune.py](app/voice/finetune.py) |
| **NVIDIA Nemotron 3.5 Super VL** | The single reasoner: triage, the world-relevance judge, meeting briefs, reading screenshots and PDF invoices (rendered to images with pypdfium2), and grading voice candidates | [app/integrations/vision.py](app/integrations/vision.py), [app/sweeps/world.py](app/sweeps/world.py) |
| **Nebius AI Cloud** | Hosts the app (CPU VM, Docker + Caddy). A short-lived preemptible GPU serves the fine-tuned voice adapter with vLLM for evaluation when Token Factory custom-weights serving isn't available | [docs/deploy-nebius.md](docs/deploy-nebius.md), [scripts/gpu_eval/](scripts/gpu_eval/) |
| **Composio** | All app access: Gmail (incl. attachments and sent mail for voice data), Google Calendar, Slack, GitHub, Linear. One session per user; OAuth through Composio's hosted flow | [app/integrations/composio_gw.py](app/integrations/composio_gw.py) |
| **Tavily** | `search` (news, per watch target) and `extract` (full article text before judging), with a daily credit cap | [app/integrations/tavily_gw.py](app/integrations/tavily_gw.py) |

Model IDs are set in `.env` and checked at startup by `scripts/smoke_live.py`, which lists close matches if an ID is wrong.

### Voice: how "sounds like you" is measured

- **Level 1, always on:** a style card (tone, length, greetings, sign-offs) written by Nemotron from your sent mail, plus the most similar past replies retrieved by embedding.
- **Level 2:** a LoRA fine-tune of `Qwen/Qwen3-8B` on Token Factory, trained on the same pairs.
- **Evaluation:** every 5th pair (by a stable hash) is held out. For each held-out message, Chief generates a reply with each candidate (no voice, style card, fine-tuned). Nemotron grades the candidates blind, with order shuffled and labels hidden, against the real reply. Embedding cosine measures closeness. A candidate only goes live if it beats the current voice on **both** metrics.
- **Two datasets:** the founder's own mail, kept private (only aggregate scores are shown anywhere), and a **public, reproducible benchmark** from the Enron corpus (`scripts/build_enron_dataset.py`), where example outputs can be published.
- Approved edits feed back into the dataset, so the voice keeps learning. A judge's clicks in demo mode never do.

Run it yourself: `python -m app.voice.eval --dataset enron:mann-k --report docs/voice-eval-report.md`.

## Real setup

1. **Keys.** Copy `.env.example` to `.env` and fill in `NEBIUS_API_KEY`, `COMPOSIO_API_KEY`, `TAVILY_API_KEY`, `OWNER_PASSWORD`, `SESSION_SECRET` and `FOUNDER_EMAIL`. The app won't start with a weak `SESSION_SECRET`. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. **Check every service:** `python scripts/smoke_live.py`. This is a PASS/FAIL table that sends nothing.
3. **Check Composio tool names:** `python scripts/verify_composio.py`.
4. **Start:** `uvicorn app.main:app`. Then open **Connections** and connect Gmail, Calendar, Slack, GitHub and Linear.
5. **Teach it your voice:** `python scripts/import_voice.py --composio --owner you@yourco.com` (or `--mbox Sent.mbox` from Google Takeout). It prints counts only. Then go to **Voice** and click **Rebuild style card**, **Run evaluation**, and **Start fine-tune** once you have 150+ replies.
6. **Public benchmark (optional):** `python scripts/build_enron_dataset.py`. This is a one-time download of about 420 MB.
7. **Watchlist:** open **Watchlist** and click **Suggest from my inbox**. Chief proposes customers, prospects and vendors from your mail, calendar and `package.json`/`requirements.txt`.

Deploying on Nebius AI Cloud: [docs/deploy-nebius.md](docs/deploy-nebius.md).

## Judge mode (the hosted demo)

Set `JUDGE_PASSWORD` and `SEND_ALLOWLIST`. Judges see everything and can approve proposals. *Send now* only reaches the allowlisted test inboxes; anything else is saved as a draft instead, and calendar invites only go to allowlisted attendees. Seeded proposals are labelled as pre-written, and judges can't add to the founder's memory or voice data. Judges can't start fine-tunes, evaluations or sweeps. Chat is rate-limited. The demo restores itself every night at 03:00 UTC (`python scripts/seed_demo.py` sets it up). Every company and person in the seeded emails is made up.

## Privacy

- Your data lives in one SQLite file under `data/` (git-ignored) on a server you control.
- Your mail is sent to Nebius for inference, training and scoring, and nowhere else.
- The Voice page and API return counts and scores, never your messages. The committed evaluation report includes example text only for the public Enron dataset.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

About 150 tests cover the agent loop (including malformed tool arguments), the read/propose boundary, approve conflicts (double clicks), judge restrictions, Composio payload normalisation, the world sweep (duplicate URLs, budget exhaustion), attachment limits, the voice dataset split and evaluation, and the API. All external services are faked; no test touches the network.

## Project layout

```
app/agent/          model gateway (Token Factory), agent loop, prompts
app/integrations/   Composio + Tavily gateways, action catalogue, payload normalisers, vision
app/proposals/      proposal store and the executor (the only place writes happen)
app/sweeps/         inbox, world and meeting-brief sweeps
app/voice/          dataset, style card + retrieval, fine-tuning, evaluation
app/watchlist/      watch targets and suggestions
app/routes/         HTTP API; app/templates + app/static: the dashboard
scripts/            smoke test, demo seeding, voice import, Enron benchmark, GPU eval kit
```

## License

MIT. See [LICENSE](LICENSE).

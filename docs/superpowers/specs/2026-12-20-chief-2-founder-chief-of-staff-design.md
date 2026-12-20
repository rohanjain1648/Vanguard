# Chief 2 — the founder's chief of staff that watches the world and learns your voice

**Date:** 2026-12-20
**Event:** Nebius AI Builder Hackathon (2nd edition) — submissions close **Thu 11 Mar 2027, 12:00 PT**; judging 12 Mar – 9 Apr 2027
**Author:** Rohan Jain (solo), drafted with Claude
**Builds on:** `docs/superpowers/specs/2026-08-31-personal-ai-chief-of-staff-design.md` (Chief v1)
**Status:** Draft — awaiting approval

---

## 1. Intent — what and why

Win the Nebius AI Builder Hackathon. That means a strong overall entry, plus a real chance at one of the
Best Use awards (NVIDIA, Tavily, Composio). Chief v1 was a generic "AI inbox assistant". It never ran against
real accounts, because the hand-built Google sign-in and the model setup were blocking. Chief 2 keeps v1's clean core and
makes it specific and non-obvious:

- **Who it is for (decided by Rohan): solo founders and very small startup teams.** They run sales, support,
  engineering and fundraising out of Gmail, Calendar, Slack, GitHub and Linear. They miss things in two places:
  in their own apps, and in the outside world. Examples: a customer's funding news, an outage at a service they depend on, a
  competitor's launch the day before a sales call.
- **What it does (decided by Rohan: "combine 1 and 2"):**
  1. **Watches the world for you.** It uses Tavily to watch the web for news about the customers, competitors, vendors
     and investors the founder actually deals with. It ties each finding to the founder's own commitments: tomorrow's
     meeting, an open thread, an open issue. Then it prepares the action, using Composio to reach the founder's real apps.
  2. **Learns your voice.** Every approve, edit and dismiss becomes training data. Chief builds a personal
     writing model through Nebius Token Factory. It proves the model improved on held-out examples before
     switching to it, and shows a "voice match" score improving on the dashboard.
- **The safety model stays as in v1.** Chief proposes; the founder approves. Every write to a connected app shows an exact
  preview of the change first. Composio's own guidance asks for this.

### What success looks like
- A 3-minute video. In it, a real (test) founder account receives a real news event, for example "Acme, a prospect you're
  meeting tomorrow, just announced a layoff". Chief connects it to the calendar meeting and the open email thread. It drafts a
  message in the founder's voice. The founder approves it, and the change visibly lands in Gmail, Slack or Linear. The
  voice-match chart shows the personal model beating the baseline.
- A hosted demo the judges can use, plus a public MIT repo with a README a stranger can follow.
- Each judging criterion has a clear answer (see §11).

## 2. Goals, non-goals, anti-goals

**Goals**
- Use **Nemotron 3.5 Super VL** on Token Factory as the main reasoning, tool-use and vision model. This is the
  eligibility condition for the NVIDIA prize, and it has to be a *meaningful* use.
- Make functional runtime calls to **Tavily** (Search, Extract, and optionally Research) and **Composio** (sessions, tool
  execution across Gmail, Google Calendar, Slack, GitHub, Linear).
- Run all hosted inference on **Token Factory**, called directly. Fine-tuning runs on **Token Factory**; the app is
  hosted on **Nebius AI Cloud**, so both Nebius products are used.
- Build a working approve → execute path. Approving performs the action through Composio, which v1 never did.
- Build a measurable voice-learning loop with a held-out evaluation.

**Non-goals**
- Multi-tenant SaaS. One founder per deployment, single user ID.
- A mobile app. Real-time push. Our own vector database (SQLite + numpy stays).
- Rebuilding on NVIDIA OpenShell/NemoClaw (approach B, rejected).
- A React/SPA frontend (approach C, rejected).

**Anti-goals** (failure even if it technically works)
- **Chief writes to a real app without the founder seeing the exact change first.** The model must never be able to call a
  write tool directly (see §5.4).
- **A noisy world feed.** If the watcher flags generic industry news that isn't tied to one of the founder's
  commitments, the product fails its core promise. Precision beats recall.
- **A demo that only works on video.** The rules require the project to "function as depicted".
- **Fake numbers.** The voice-match score must come from a real held-out evaluation, not be invented.
- **Running out of credits** during judging (9 Apr 2027), leaving the hosted demo dead.

## 3. Constraints

- **Rules:** the project is an update of v1, so it must be **significantly updated after 18 Dec 2026**, and the description must
  say how. Public repo with an OSI license at the root (MIT, already present). Video under 3 minutes on YouTube, with audio
  explaining how Nebius is used. The hosted project must stay accessible through judging, with test credentials provided.
- **Prize eligibility:** NVIDIA requires meaningful use of Nemotron 3.5 Super VL. Tavily and Composio require a functional
  runtime call. A project can win at most one overall prize and one bonus prize.
- **Budget:** $25 Token Factory, $25 AI Cloud and $25 Tavily credits from the Builder Program. More credits can be
  requested on the Nebius Discord. Tavily's free tier is 1,000 credits/month; Search costs 1–2 credits, Extract 1 per 5 URLs.
- **Token Factory facts (from docs, 2026-12-20):** base URL `https://api.tokenfactory.nebius.com/v1/`; OpenAI-style
  `tools` and `response_format` (`json_schema`); image inputs as `image_url` content parts (URL or base64).
  Fine-tuning: `POST /v1/files` (purpose `fine-tune`), `POST /v1/fine_tuning/jobs` (`lora: true`, `lora_r`, …),
  conversational JSONL whose last message is from the assistant. LoRA-capable bases include `Qwen/Qwen3-8B`,
  `Qwen/Qwen3-32B` and `meta-llama/Meta-Llama-3.1-8B-Instruct`. **Serving a fine-tuned model appears to need a
  Dedicated Endpoint, and custom weights are in beta, by request.** That costs real money and may need approval, which
  shapes §5.6.
- **Unverified until we have an API key:** the exact Token Factory model ID for Nemotron 3.5 Super VL, and its
  tool-calling quality. The current embedding model ID (docs show `BAAI/bge-en-icl`). The exact Composio tool slugs
  for the Gmail, Calendar, Slack and Linear toolkits.
- **Stack already in place:** Python 3.12 (Composio needs ≥3.11), FastAPI, APScheduler, SQLite, openai SDK.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **A** | **Grow v1.** Keep the FastAPI monolith, agent loop, skill registry and SQLite memory. Replace the hand-built Google connectors with Composio. Add the world watcher, proposals and executor, the voice-learning pipeline, and a redesigned no-build web UI. One container on a Nebius AI Cloud VM. | Plain HTML/JS UI, not a component framework. | **Chosen** (Claude's call; Rohan handed over the how) |
| B | Rebuild on NVIDIA OpenShell / NemoClaw always-on agent stack. | Earns NVIDIA goodwill, but means a new framework, throws away working code, and is the riskiest demo. | Rejected |
| C | Split into a React frontend and API, with Postgres. | Slicker UI, but two deployments and more failure points. The polish earns little under these criteria. | Rejected |

## 5. Design

### 5.1 Architecture

```
Browser — single page (Jinja2 + vanilla JS + Tailwind): Today feed · Watchlist · Voice · Chat · Connections
   │ HTTP (JSON)  + SSE for chat/agent progress
FastAPI monolith (Docker, Nebius AI Cloud CPU VM, Caddy HTTPS, SQLite on persistent disk)
   ├─ Model gateway (app/agent/client.py) ── Nebius Token Factory
   │     roles: reasoner = Nemotron 3.5 Super VL (tools + vision) · embedder · voice (style-card or fine-tuned endpoint)
   ├─ Agent loop (app/agent/loop.py) — same hand-rolled tool loop as v1, plus a read/propose split
   ├─ Skill registry — local skills + curated Composio READ tools + Tavily skills + propose_action
   ├─ Composio gateway (app/integrations/composio_gw.py) ── Composio session for one user_id
   │     toolkits: gmail, googlecalendar, slack, github, linear
   ├─ Tavily gateway (app/integrations/tavily_gw.py) ── Search / Extract (/ Research)
   ├─ Proposals + Executor (app/proposals/) — the only code path that runs Composio WRITE tools
   ├─ Voice pipeline (app/voice/) — dataset builder, style card, eval harness, Token Factory fine-tune jobs
   ├─ Memory (app/memory.py) — facts + embeddings, chat history (unchanged)
   └─ Scheduler — inbox sweep · world sweep · voice refresh · fine-tune poller
```

**Removed from v1:** `app/auth/google_oauth.py`, `app/auth/crypto.py`, `app/connectors/{gmail,calendar}.py`, the
`credentials` table, and the Google and Fernet env vars. Composio owns app sign-in and token storage.

### 5.2 Model gateway
- Base URL `https://api.tokenfactory.nebius.com/v1/`. Model IDs come from env (`NEBIUS_REASONER_MODEL`,
  `NEBIUS_EMBEDDING_MODEL`, `NEBIUS_VOICE_BASE_MODEL`, optional `NEBIUS_VOICE_ENDPOINT_MODEL`).
- At startup, `GET /v1/models` checks that the configured IDs exist. If one is missing, startup fails with a
  clear message listing close matches.
- Every call is logged to a `model_calls` table: role, model, prompt and completion tokens, latency, ok/error. The UI
  shows a "Runs on Nebius" panel with these numbers, which is useful in the video and honest for judges.
- Vision helper: `describe_image(bytes | url, question)` sends `image_url` parts to the reasoner. PDF attachments are
  rendered to page images with `pypdfium2`, first 3 pages max.
- Retries and timeouts as in v1. Structured outputs use `response_format: json_schema` where the model supports it.
  Otherwise they fall back to a forced tool call, which is v1's `flag_item` pattern.

### 5.3 Composio gateway
- One `Composio()` client and one session for `user_id = settings.founder_user_id` (default `"founder"`). The session
  ID is stored in a `kv` table and reused with `composio.use(session_id)`.
- **Connections page:** for each toolkit, show its status. "Connect" calls `session.authorize(toolkit,
  callback_url=APP_BASE_URL + "/connections/callback")` and redirects. A toolkit is used only when its connection is
  `active`.
- **Tool catalogue** (`app/integrations/tool_catalog.py`): one file maps our capabilities to Composio tool slugs and
  says whether each is `read` or `write`. For example: list recent emails, fetch thread, list sent emails, get attachment → read;
  create draft, send email, create/update calendar event, post Slack message, create GitHub issue, create Linear
  issue → write. Slugs are confirmed at build time with `session.search(...)` and the toolkit docs, never guessed.
  A startup self-check verifies them.
- All calls go through `session.execute(slug, arguments=...)`. Read `result_type`: `completed`, `failed` or `blocked`.

### 5.4 The read/propose split (the safety boundary)
- The agent loop is given **read** tools (Composio reads, Tavily, memory, the vision helper) and one write-like skill:
  **`propose_action(kind, title, why, citations[], toolkit_action, arguments, draft_text?)`**. It is **never** given
  Composio write tools.
- `propose_action` validates `toolkit_action` against the write list in the catalogue and validates the arguments against that tool's
  schema. It then stores a **proposal**. Nothing is executed.
- The **Executor** (`app/proposals/executor.py`) runs a proposal's write tool only from the
  `POST /api/proposals/{id}/approve` handler. If the founder edited the draft or arguments, the edited version runs.
- **Email policy:** an email proposal has two buttons. "Save as Gmail draft" is the default and creates a draft.
  "Send now" sends. Calendar, Slack, GitHub and Linear writes run on approve.
- **Proposal preview:** each card shows exactly what will change, for example: "Post in #sales: …", or "Create Linear issue
  in team ENG: title / description", or "Move 'Acme sync' from Thu 10:00 to Fri 14:00".

### 5.5 Sources of work (what creates proposals)
1. **Inbox and calendar sweep** (every 15 min, as in v1, now through Composio). New emails and events go through the agent loop in
   triage mode → `propose_action` for items that need the founder. Attachments that are images or PDFs are read with
   the vision helper. Example: an invoice gets its amount and due date extracted; a customer's bug screenshot becomes a GitHub or
   Linear issue proposal with a description written from the image.
2. **Slack and GitHub sweep** (same tick). Slack mentions or DMs, and new GitHub issues on watched repos, go through the
   same triage path.
3. **World watcher** (every 3 h by default, with a daily credit cap):
   - **Watchlist** (`watch_targets`): name, kind (`customer | prospect | competitor | vendor | investor | topic`), search
     query, optional domains, enabled. **Auto-suggested** from the founder's own data, and the founder confirms each one.
     Sources: frequent external email domains and calendar attendees' companies → customers and prospects; repo
     dependency manifests via GitHub (`package.json`, `requirements.txt`, …) → vendors; plus manual entries.
   - Per target: Tavily Search (`topic="news"`, `time_range="day"`, `max_results=5`). New results are deduplicated by URL hash
     into `world_signals`. For candidates that look promising, Tavily Extract gets the full text.
   - **Relevance judge** (Nemotron, structured output). Inputs: the signal plus a "commitments context", built fresh each sweep from
     the next 7 days of calendar events, open email threads with that company, and open issues mentioning it. Output:
     `{relevant: bool, score 0–1, linked_commitment, why, suggested_action}`. Only relevant signals with score ≥ threshold
     (default 0.7) become proposals, each citing its source URLs and the linked commitment.
   - **Briefings:** before each calendar meeting with an external attendee (looking 12 h ahead), Chief prepares a short
     cited brief on that attendee's company (Tavily Search, and Research if budget allows). It appears as a
     "Brief" card with no write action.
4. **Chat** (ad hoc). Same loop, same tools. It can answer "what changed with Acme this week?" with citations and
   can create proposals ("draft a reply to Dana in my voice").

### 5.6 Voice learning — two levels, one honest evaluation

**Dataset.** `voice_examples`: `(context, reply, source, dataset, created_at, split)`. There are two datasets
(decided by Rohan: "mine + public set"):
- **`rohan` — the demo founder's real voice, kept private.** It is imported once from Rohan's own sent mail by
  `scripts/import_voice.py`. The import accepts either a Google Takeout `.mbox` file or a local, owner-only Composio Gmail connection to his
  real account. That connection is never made from the hosted instance's test session. Pairs are (message replied to → Rohan's
  reply), with quoted text stripped. **Privacy rules:**
  - A PII scrub at import replaces other people's email addresses, phone numbers and street addresses with placeholders.
  - The raw export and `data/` are git-ignored.
  - The output is a **voice pack** (`data/voice_pack.json`: train pairs + style card). It is copied to the hosted VM by hand, never committed.
  - The UI and the committed eval report show **aggregate scores, dataset size and the style card only**, never example text.
  - Retrieval examples go into prompts but are never displayed.
- **`enron:<user>` — a public, reproducible benchmark.** It uses real human writing from the public Enron email corpus. The builder picks 2–3
  prolific senders with ≥300 reply pairs each. `scripts/build_enron_dataset.py` downloads the corpus and builds the pairs with
  the same extraction code. All results on it, including examples, can be committed, so anyone can rerun the evaluation.
- **Bootstrap for a real user's own deployment:** the same import code runs against their connected Gmail
  (`source="sent_history"`, up to 300 pairs).
- **Ongoing:** every approved or edited email or Slack proposal adds `(context, final_text)`. Edits are the strongest
  signal. Dismissals with a reason are stored in `feedback_events` but are not training targets.
- **Split:** a deterministic hash puts 20% in `test`. Test examples are never used for prompting or training.

**Level 1 — personalisation without training (always on, the default in the hosted demo).**
- A **style card**: Nemotron summarises the founder's writing from a sample of train pairs (greeting and sign-off
  habits, length, tone, phrases, what they never say). It is regenerated after every 20 new examples or daily, and versioned.
- **Retrieval few-shot:** the 4 most similar train pairs by embedding are added to the drafting prompt.

**Level 2 — a fine-tuned personal model on Token Factory.**
- When ≥ 150 train examples exist, or on demand from the Voice tab: export JSONL as `{"messages":[system(style
  card), user(context), assistant(reply)]}`, then `POST /v1/files`, then `POST /v1/fine_tuning/jobs` (LoRA, base from
  `NEBIUS_VOICE_BASE_MODEL`, default `Qwen/Qwen3-8B`, suffix `chief-voice-vN`). The scheduler polls the job (≥15 s
  interval) and records status, events and checkpoints in `voice_models`.
- **Serving the fine-tuned model (decided by Rohan: "ask + GPU fallback", within Builder Program credits only):**
  - Path 1 is a **Token Factory endpoint**. On day 1, ask on the Nebius Discord for custom-weights / LoRA serving access and extra
    credits. If granted, set `NEBIUS_VOICE_ENDPOINT_MODEL` and the voice role and evaluation use it.
  - Path 2 is a **short-lived Nebius AI Cloud preemptible GPU VM**, the fallback. `scripts/gpu_eval/` holds a cloud-init plus a
    vLLM OpenAI-compatible server. It loads the base model and the LoRA adapter, taken from the Token Factory job's checkpoint if it can be
    downloaded. If not, `scripts/gpu_eval/train_lora.py` trains the same LoRA on the same JSONL with TRL on that VM. The VM runs only for
    an evaluation or a recording session, and the script tears it down afterwards. The evaluation reaches it through
    `VOICE_EVAL_BASE_URL`. This is still all-Nebius compute, which the rules allow.
  - With neither path live, the fine-tuned model is not served, and Level 1 stays active.

**Evaluation harness** (`app/voice/eval.py`, also a CLI: `python -m app.voice.eval --dataset rohan|enron:<user>`). On
the held-out test split of the chosen dataset it runs every candidate: `baseline` (reasoner, no personalisation),
`style_card`, and `finetuned` (served through Path 1 or Path 2 above).
Metrics:
- Embedding cosine similarity to the founder's real reply.
- A Nemotron judge's 1–5 rating, from the question "would the founder send this unchanged?", given the style card and the real reply as reference. The
  judge sees candidates in random order and doesn't know which is which.
- Simple style statistics (length ratio, greeting and sign-off match).

Results go to `voice_evals` and to the Voice tab's chart. **Promotion rule:** the active voice switches only if
the candidate beats the current one on the mean judge score *and* on cosine similarity. The report is also written to
`docs/voice-eval-report.md` for the submission.

**Hosted demo:** it runs Level 1 with the `rohan` voice pack. The Voice tab shows the recorded Level-2 evaluation for both
datasets. If Nebius grants serving access or credits, set the env var and Level 2 serves live with no code change.
**Spending:** Builder Program credits plus any extra credits granted, and nothing else unless Rohan says otherwise.

### 5.7 Data model (SQLite, new or changed tables)
- `kv(key PK, value)`: Composio session ID, checkpoints (`last_inbox_sweep`, `last_world_sweep`), voice-active
  pointer.
- `proposals(id, created_at, source, kind, title, why, citations_json, toolkit_action, arguments_json, draft_text,
  preview_text, status[pending|approved|executed|failed|dismissed], edited_arguments_json, edited_draft_text,
  result_json, voice_version)`. This replaces v1's `triage_items`.
- `feedback_events(id, proposal_id, decision[approve|edit|dismiss], reason, created_at)`
- `watch_targets(id, name, kind, query, domains_json, origin[suggested|manual], status[suggested|active|muted])`
- `world_signals(id, target_id, url_hash UNIQUE, url, title, snippet, extracted_text, published_hint, judged_json,
  proposal_id, created_at)`
- `voice_examples`, `voice_style_cards(version, text, created_at)`, `voice_models(id, job_id, base_model, status,
  file_id, endpoint_model, created_at)`, `voice_evals(id, candidate, n, cosine_mean, judge_mean, details_json,
  created_at)`
- `model_calls(id, role, model, prompt_tokens, completion_tokens, latency_ms, ok, created_at)`, `tavily_calls(id, kind,
  credits_est, created_at)`
- Unchanged: `memory_facts`, `conversations`, `tasks`, `scheduler_state` (folded into `kv`).
- Migrations: v1 tables that are no longer used are dropped by a one-off migration in `init_db` (single-user app, no data worth keeping).

### 5.8 UI (one page, no build step)
```
┌ Chief ───────────────────────────── [Runs on Nebius: 1,284 calls · Nemotron 3.5 Super VL] ┐
│ Today | Watchlist | Voice | Chat | Connections                                              │
├─────────────────────────────────────────────────────────────────────────────────────────────┤
│ [WORLD] Acme announced 15% layoffs — you meet their CTO tomorrow 10:00          score 0.91 │
│   Why: linked to "Acme pilot sync" (Calendar) + open thread "Pilot pricing" (Gmail)         │
│   Sources: techcrunch.com/…  acme.com/blog/…                                                │
│   Proposed: Email Dana Kim (draft in your voice) ▸ [edit]                                   │
│   [Save as draft] [Send now] [Dismiss ▾]                                                    │
│ [INBOX] Invoice from Vercel (PDF read by Nemotron VL): $412 due Jan 3                       │
│   Proposed: Create Linear issue "Pay Vercel invoice" in OPS  [Approve] [Edit] [Dismiss]     │
│ [BRIEF] Before 14:00 call with Northwind: 3 things changed this week (cited)                │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
Voice tab: voice-match chart per version (baseline / style card / fine-tuned) · dataset size · style card text ·
           fine-tune jobs with live status · [Start fine-tune] [Run evaluation]
Watchlist: suggested targets (accept/mute) · active targets · last signals per target
```
The UI is redesigned with care: typography, spacing, clear source badges, keyboard shortcuts (`a` approve, `e` edit, `d` dismiss).
The `impeccable`/frontend-design skills are used at build time.

### 5.9 Deployment and demo environment
- `Dockerfile` (python:3.12-slim) + `docker-compose.yml` (app + Caddy). Deployed to a small Nebius AI Cloud CPU VM,
  with SQLite on the VM's persistent disk. `scripts/deploy_nebius.md` documents the steps.
- **Demo identity:** test accounts only: a test Gmail/Google Calendar, a test Slack workspace, a test GitHub repo,
  a free Linear workspace. Composio connects these to the hosted instance.
- **Judge access and judge mode (Claude's call).** Two passwords set two roles: `OWNER_PASSWORD` (Rohan) and
  `JUDGE_PASSWORD` (given in the testing instructions), each with its own session cookie. In the **judge** role:
  - Email "Send now" only goes to a recipient allowlist (`SEND_ALLOWLIST`, the test identities). Other
    recipients fall back to "Save as draft", with a notice.
  - Approvals and edits are **not** written to `voice_examples` (they are tagged `actor=judge` in `feedback_events`).
  - "Start fine-tune" and "Run evaluation" are hidden and refused server-side. Chat is rate-limited (`JUDGE_CHAT_PER_HOUR`).
  - A **nightly reset job** (03:00 UTC) and an owner-only "Reset demo" button restore the seeded scenario:
    proposals, watchlist and seed messages. The scenario therefore keeps working as depicted through 9 Apr 2027.
    Real world signals found since the last reset are kept.
  Writes only ever reach the test accounts.
- **Seed script** `scripts/seed_demo.py`. It sends a realistic founder scenario into the test accounts through Composio from a
  second test identity: prospect threads, a vendor invoice PDF, a customer bug screenshot, upcoming meetings. It also seeds
  the watchlist. The "world" side is always real Tavily news. The demo picks watch targets (real public companies)
  that are reliably in the news, so a relevant signal shows up on the day of recording.
- **Budget guard:** daily Tavily credit cap (`TAVILY_DAILY_CREDIT_CAP`, default 40), and world sweeps skip once it is
  reached. Token usage is visible in the UI. Ask on the Nebius Discord for credits to cover the VM through 9 Apr 2027.

### 5.10 Error handling
- Composio `failed`/`blocked` → the proposal moves to `failed` with the error shown and a "Retry" button. An expired connection →
  the Connections page shows "Reconnect". The `composio.connected_account.expired` webhook is optional.
- A Tavily 429/432/433 → that world sweep is skipped and logged, and the budget banner shows in the UI.
- Model errors → as in v1: chat shows the error inline, and sweep failures don't advance their checkpoint.
- Fine-tune job `failed` → its events are shown in the Voice tab, and Level 1 is unaffected.

### 5.11 Testing
- Unit tests use fakes for the three external gateways (Composio, Tavily, Token Factory). Fakes implement the same small
  interfaces, which is v1's connector pattern applied to gateways.
- Key tests:
  - The loop can never execute a write tool (attempting one returns an error to the model).
  - `propose_action` rejects unknown or read slugs and bad arguments.
  - Approve runs edited arguments; dismiss records feedback.
  - World judge threshold filtering; URL deduplication.
  - The dataset split never leaks test examples into prompts or JSONL.
  - Eval promotion rule.
  - Fine-tune job state machine.
- `scripts/smoke_live.py`: an opt-in live check against real keys. It lists models, makes one Composio read, one Tavily
  search, and one vision call on a sample image.
- The existing 12 v1 tests are updated or replaced where the code they cover is removed.

## 6. Decided by Rohan
- Direction: combine "watches the world" with "learns your voice", built on Chief v1.
- Audience: solo founders.
- Voice data: Rohan's own sent mail, kept private (scores only), plus the public Enron corpus as a reproducible benchmark.
- Fine-tuned model serving: ask Nebius for access and credits, with a preemptible Nebius AI Cloud GPU as the fallback; stay within Builder
  Program credits.

## 7. Claude's calls (correct any of these)
- Approach A (grow v1). Name stays **Chief** (the code and DEVPOST.md use it; the README's "Vanguard" gets renamed).
- Toolkits: Gmail, Google Calendar, Slack, GitHub, Linear.
- Email approval offers "Save as draft" (default) and "Send now".
- Voice Level 2 base model `Qwen/Qwen3-8B` (LoRA). The builder may switch after a first evaluation.
- Hosted judging demo runs voice Level 1 with Rohan's voice pack; the UI never shows his example emails.
- A PII scrub on import; the voice pack is copied to the VM by hand and never committed.
- World sweep every 3 h, relevance threshold 0.7, daily Tavily cap 40 credits.
- Owner and judge passwords. Judge mode: send allowlist, no voice capture, no fine-tune or eval triggers, chat rate limit, and a
  nightly reset and reseed of the demo scenario.

## 8. Left to the builder
- Exact Composio tool slugs and argument shapes (confirm with `session.search` and the toolkit docs; record them in `tool_catalog.py`).
- The exact Nemotron 3.5 Super VL model ID and whether it needs a reasoning toggle. The embedding model ID.
- Prompt wording; the Tavily query construction for each target kind; the judge rubric's exact text.
- File layout inside `app/` beyond what §5.1 names. CSS details within the design direction in §5.8.

## 9. Risks
| Risk | Mitigation |
|---|---|
| Nemotron 3.5 Super VL is not on Token Factory, or calls tools poorly | Verify on day 1 (`scripts/smoke_live.py`). Fallback: a forced single tool call plus `json_schema` outputs. If it's absent from Token Factory, ask on the Nebius Discord. |
| Serving the fine-tuned model needs a paid dedicated endpoint or beta access | Ask on Discord on day 1. Fallback: a temporary vLLM on a preemptible Nebius AI Cloud GPU, used only for evaluation and recording. Level 1 stays the live default. |
| Rohan's private emails leak | PII scrub, git-ignored `data/`, a voice pack that is never committed, a UI that shows only aggregates, and a test asserting that the eval report and API responses contain no example text from the `rohan` dataset. |
| Composio slugs or SDK change | All slugs in one catalogue file with a startup self-check. Pin the SDK version. |
| Noisy world signals | Commitment-linked judge, threshold, founder confirms watch targets, mute per target. |
| Credits run out before 9 Apr 2027 | Budget guard, cheap CPU VM, request credits on Discord early. |

## 10. Rough milestones (for the plan to refine)
1. Foundation: config/env rework, Token Factory gateway and model check, Composio gateway and Connections page, remove the Google code.
2. Proposals and Executor, with the read/propose split; inbox and calendar sweep via Composio; vision on attachments.
3. World watcher: watchlist plus suggestions, Tavily search/extract, relevance judge, briefings.
4. Voice: private import + Enron dataset builder, style card, retrieval, eval harness, Token Factory fine-tune jobs,
   GPU fallback scripts. (Day 1, outside the code: post the Discord request for access and credits; Rohan exports his Takeout mbox.)
5. UI redesign; seed script; deploy to Nebius AI Cloud; README, DEVPOST and video script.

## 11. How this answers the judging criteria
- **Technological implementation:** Nemotron VL tool use plus vision; a safe read/propose architecture; real Composio
  writes; Token Factory inference, embeddings and fine-tuning; hosted on AI Cloud; a measured evaluation.
- **Presentation & documentation:** one storyline video (world event → linked commitment → voice draft → approve →
  lands in the app → voice chart). The README has a quick start and a seeded demo.
- **Potential impact:** a specific audience (solo founders) with a specific pain: missed context across apps and the web,
  and hours spent writing.
- **Quality of the idea:** watching the world *relative to your own commitments*, plus a personal writing model that has to prove it
  improved on held-out data before it gets switched on. Both are non-obvious uses of Token Factory.

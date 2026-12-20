# Chief — a chief of staff for solo founders

## Elevator pitch
Chief reads your inbox (attachments included), watches the news about the companies you depend on, and hands you ready-to-approve actions written in your own voice. It runs on Nebius Token Factory with NVIDIA Nemotron 3.5 Super VL and a LoRA fine-tune of how you write.

## Inspiration
Solo founders are the whole company's inbox, and the costly misses are the ones you never read. A vendor changes its pricing. A customer sends a screenshot of a broken checkout. A reply goes out sounding like a bot. My first version of Chief triaged Gmail and Calendar. This version tries to be what a real chief of staff is for a founder: someone who sees the world on your behalf and writes the way you would.

## What it does
- **Reads everything, including attachments.** Every 15 minutes Chief sweeps Gmail, Calendar, Slack mentions and GitHub issues. Nemotron 3.5 Super VL reads screenshots and PDF invoices (rendered page by page), so "checkout fails, see screenshot" becomes a GitHub issue with repro steps, and an invoice becomes a Linear task with the amount and due date.
- **Watches the world relative to your commitments.** You get a watchlist of customers, prospects, competitors and vendors, suggested from your own mail, calendar and dependency files. Every few hours Tavily searches the news for each target and extracts the full article. Nemotron then judges each story against your open threads, upcoming meetings and issues. Only stories that touch a commitment become proposals, with citations and the action already drafted.
- **Briefs you before meetings.** For any meeting in the next 12 hours with someone outside your company, Chief researches the company and writes a short brief.
- **Writes like you, and proves it.** Drafts are rewritten using a style card plus your most similar past replies (Level 1), or a LoRA fine-tune of your sent mail on Token Factory (Level 2). Each voice version is scored blind on held-out replies, both on a private dataset (your mail, aggregates only) and a public Enron benchmark anyone can reproduce. It only goes live if it beats the current voice on both judge score and embedding similarity.
- **Never acts alone.** The model can only read and propose. Writes happen after you click approve: *Save as draft*, *Send now*, *Approve*. Edits you make before approving teach the voice model.

## How we built it
- **Nebius Token Factory** for all inference, called directly through its OpenAI-compatible API. That covers chat and tool calls, structured JSON judgements (`json_schema` with a forced-tool fallback), multimodal vision and embeddings. It also handles fine-tuning: training data is uploaded with `POST /v1/files`, and a LoRA job is started with `POST /v1/fine_tuning/jobs`, with a status poller feeding the dashboard.
- **NVIDIA Nemotron 3.5 Super VL** is the one reasoner and vision model. One model does triage, attachment reading, relevance judging, briefs and blind evaluation grading.
- **Nebius AI Cloud** hosts the app: Docker and Caddy on a CPU VM. A preemptible GPU VM with vLLM serves the voice adapter for evaluation when custom-weights serving on Token Factory isn't enabled. A cloud-init and serve script are included, and the VM is deleted afterwards.
- **Composio** for Gmail, Calendar, Slack, GitHub and Linear, with one session per user. Our own catalogue maps 16 named actions to Composio tools, validates arguments, and renders a human-readable preview before anything is written.
- **Tavily** `search` and `extract` for the world watcher, with deduplication by normalised URL and a hard daily credit cap.
- FastAPI, SQLite with numpy cosine search, APScheduler, and a vanilla-JS dashboard. Roughly 150 tests, all with in-process fakes, so the whole system runs and is tested without keys (`CHIEF_FAKE_SERVICES=1`).

## What changed since v1
v1 (the first Nebius hackathon) was a Gmail/Calendar triage bot with direct Google OAuth. Everything below is new since Dec 18, 2026:
- Removed the hand-written Google connectors and OAuth/crypto layer. Added Composio for five apps (Gmail, Calendar, Slack, GitHub, Linear), with an action catalogue, validation and previews.
- A read/propose/approve architecture. The model can no longer call write tools at all, and an executor with atomic claims prevents double-execution.
- The world watcher (Tavily), watchlist suggestions, and commitment-aware relevance judging.
- Vision on attachments (screenshots and PDFs) with NVIDIA Nemotron 3.5 Super VL.
- Meeting briefs for external attendees.
- Voice learning: dataset extraction from sent mail, a style card plus retrieval, Token Factory LoRA fine-tuning, a blind held-out evaluation, promotion rules, a public Enron benchmark, and a GPU evaluation kit for Nebius AI Cloud.
- Judge mode: two roles, a send allowlist, rate limits and a nightly demo reset. Also a redesigned dashboard with keyboard triage, a fake-services mode, and a live smoke test.

## Challenges we ran into
- **Odd tool payloads.** Composio tool outputs vary in shape, so every normaliser searches defensively and never raises. Malformed model tool arguments are fed back to the model as errors instead of crashing the loop.
- **Judging relevance without spamming.** Most news is irrelevant. Chief extracts the full text, judges only the top two signals per target, needs a score of at least 0.7 and a named commitment, and stores every URL hash so nothing is judged twice.
- **Measuring voice honestly.** Splits are hash-based so they're stable across imports. Judge order is shuffled and candidate names hidden. Promotion needs both metrics to improve. Private mail never appears in reports.
- **Serving a fine-tuned model.** Custom-weights serving on Token Factory is by request, so we built a fallback: the same adapter on a short-lived Nebius GPU with vLLM, behind the same interface.

## Accomplishments that we're proud of
- One model, Nemotron 3.5 Super VL, carries reasoning, vision and evaluation grading.
- The safety boundary is in the architecture, not the prompt.
- A voice claim backed by a reproducible public benchmark.

## What we learned
- A plain tool loop with strict read/propose separation is easier to trust than a framework.
- "Relevant to me" needs the user's commitments as context. Keyword alerts aren't enough.
- Evaluation design, especially held-out splits, blind grading and two metrics, matters more than the fine-tune itself.

## What's next for Chief
Multi-founder workspaces, more sources (Notion, Stripe events), scheduled voice retraining, and serving the voice adapter on a Token Factory dedicated endpoint.

## Built with
nebius-token-factory, nebius-ai-cloud, nvidia-nemotron, composio, tavily, python, fastapi, sqlite, numpy, apscheduler, vllm, peft, docker, caddy

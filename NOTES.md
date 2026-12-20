# Build notes and feedback on Nebius, NVIDIA and partner tooling

A running log kept during the v2 build, for the hackathon feedback requirement.
Notes marked *(to confirm live)* were written before keys were available. Update
them after the first `scripts/smoke_live.py` run.

## Nebius Token Factory
- The base URL moved to `https://api.tokenfactory.nebius.com/v1/`. Older guides
  and samples still show `api.studio.nebius.com`. A redirect or a clear notice
  on the old host would save time.
- OpenAI compatibility made the client simple: one SDK covers chat, tools,
  vision, embeddings, files and fine-tuning jobs.
- Fine-tuning: the JSONL format (the last message must be the assistant's) and the
  `lora: true` hyperparameters are clear. The open question is serving. Custom-weights
  serving is a beta by request, so we built a GPU fallback. A documented path
  from "fine-tuning job finished" to "call it by model ID" would make Level 2
  personalisation a one-click story. *(to confirm live)*
- Structured output: we try `response_format: json_schema` first and fall back
  to a forced tool call, so models without JSON mode still work. *(record which
  path Nemotron takes)*

## Nebius AI Cloud
- The app runs on a small CPU VM with Docker and Caddy. The GPU evaluation runs on a
  preemptible VM with cloud-init. *(record VM preset, boot time and cost)*

## NVIDIA Nemotron 3.5 Super VL
- Used as the one model for reasoning, vision on attachments, and blind grading.
- The exact model ID on Token Factory is configured by env and checked by
  `smoke_live.py`. *(record the confirmed ID)*

## Composio
- The session API (`create(user_id, toolkits)` → `execute` / `authorize`) is
  pleasant. Tool output shapes vary by toolkit, so we normalise defensively.
- Installing `composio` 0.37 upgraded the `openai` SDK; `pip check` stayed clean.
- `scripts/verify_composio.py` checks our slugs and argument names against the
  live catalogue. *(record any renames it finds)*

## Tavily
- `search` + `extract` with `topic="news"` and `time_range` cover the world
  watcher. We cap daily credits in our own code to stay within the free tier.

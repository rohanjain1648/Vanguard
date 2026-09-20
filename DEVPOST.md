# Chief — A Personal AI Chief-of-Staff

## Elevator Pitch
Chief is an always-on, private AI assistant that proactively triages your Gmail and Google Calendar in the background, flagging what needs your attention with suggested actions and ready-to-send drafts. Built for the Nebius x NVIDIA Global AI Hackathon (Personal AI Track).

## Inspiration
Most "AI assistants" today are purely reactive—they sit idle until you open a chat window and ask them a question. A real chief of staff doesn't wait for you to ask; they work *between* your check-ins. They read your inbox and calendar, decide what actually matters, and have a draft or a plan ready when you sit down. 

We wanted to build a small, honest attempt at that paradigm: a proactive agent running on your own Google account, keeping your data private in a single SQLite file you control end-to-end.

## What it does
Chief operates in two distinct modes to serve as your ultimate personal assistant:

1. **Background Triage (The "Always-On" mode):** Every 15 minutes, Chief wakes up and checks your Gmail and Google Calendar. It uses an agent loop to evaluate new emails and events, proactively flagging items that require your attention. For each flagged item, it provides a suggested action—such as drafting a reply to an important email or proposing to reschedule a conflicting meeting. It never sends an email or finalizes a calendar action without your explicit confirmation.
2. **Ad-Hoc Chat:** A chat interface where you can ask Chief to perform tasks ("clear my afternoon," "who do I still owe a reply to?"). Chief answers these using a semantic memory of your stated preferences and past interactions.

## How we built it
Chief is designed as a single FastAPI service (monolith) consisting of five core components:

* **Inference via Nebius & NVIDIA:** The brains of the operation. All reasoning, tool-calling, and embeddings run through **Nebius Token Factory's** OpenAI-compatible endpoint, powered by an **NVIDIA open-source model (Nemotron)**.
* **Agent Loop:** A custom, hand-rolled tool-calling loop (eschewing heavy agent frameworks) that allows the model to reason and execute tools iteratively.
* **Skills & Connectors:** Plain Python functions with JSON schemas (e.g., `draft_reply`, `schedule_event`). The Connectors act as the only layer talking to the Gmail and Calendar APIs, ensuring modularity.
* **Memory System:** A local SQLite database storing durable facts (with embeddings for cosine-similarity semantic recall), a rolling chat history, and the triage queue. We intentionally avoided complex external vector DBs to keep the footprint small and local.
* **Background Scheduler:** An in-process `AsyncIOScheduler` that runs the agent loop in "triage" mode independently of the UI.
* **Hosting:** The entire application is deployed on a small **Nebius AI Cloud** CPU instance.

## Challenges we ran into
* **Structured Output in Triage Mode:** Getting the model to reliably output structured data for the dashboard (subject, reason, suggested action, draft reference) instead of conversational prose required enforcing a strict `flag_item(...)` tool call as the final step of the triage loop.
* **Model Tool-Calling Quirks:** We had to adapt to specific function-calling behaviors of the NVIDIA model, ensuring that if a tool call failed (e.g., an expired OAuth token), the error was cleanly fed back into the prompt so the model could react gracefully (like asking the user to re-authorize) instead of crashing silently.
* **Keeping it Lightweight:** Implementing a semantic memory search using just SQLite, float32 blobs, and numpy (brute-force cosine similarity) required careful design but ultimately removed the need for an external Vector DB, significantly reducing architectural complexity.

## Accomplishments that we're proud of
* **True Proactivity:** successfully implementing the background scheduler so Chief genuinely works *while you are away*, bringing the "Chief of Staff" experience to life.
* **Safety First:** Building a hard boundary where Chief can draft and propose, but *never* send an email or finalize an event without the user clicking "Accept" in the dashboard.
* **End-to-End Nebius/NVIDIA Integration:** Seamlessly integrating Nebius Token Factory for both chat and embeddings, and hosting the final product on Nebius AI Cloud within a single weekend.

## What we learned
* **The Power of Vanilla Python:** We learned that for many agentic workflows, a hand-rolled tool loop with plain Python functions is vastly easier to debug, extend, and reason about than heavily abstracted agent frameworks.
* **NVIDIA Models excel at Tool Calling:** The NVIDIA open-source models available on Nebius proved highly capable of complex, multi-step tool execution, which was the absolute core requirement for our agent loop.

## What's next for Chief
While Chief is currently a single-user application using local SQLite, the architecture is ready to scale:
* **Multi-tenant Auth:** Expanding Google OAuth to support multiple users securely.
* **Postgres Migration:** Moving from SQLite to PostgreSQL for durability across redeploys in a production environment.
* **More Connectors:** Adding integrations for Slack, Notion, and To-Do apps to give Chief a more complete picture of the user's working life.
* **Mock/Offline Connectors:** Implementing offline fallbacks for local development and testing.

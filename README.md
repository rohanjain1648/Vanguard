# Vanguard — A Personal AI Chief-of-Staff

![Vanguard Cover](chief_cover_image_1789828452089.jpg)

Built for the **Nebius x NVIDIA Global AI Hackathon** (Personal AI Track). Vanguard is an always-on assistant that watches your Gmail and Google Calendar in the background, proactively flags what needs your attention with a suggested action (and an already-prepared draft reply), and answers ad-hoc requests in a chat interface using memory of your stated preferences.

## Table of Contents
1. [The Problem](#1-the-problem)
2. [The Solution](#2-the-solution)
3. [Innovation](#3-innovation)
4. [Features](#4-features)
5. [User Journey](#5-user-journey)
6. [System Architecture](#6-system-architecture)
7. [Workflow & Orchestration](#7-workflow--orchestration)
8. [Data Flow & State Management](#8-data-flow--state-management)
9. [Tech Stack](#9-tech-stack)
10. [AI Deep Dive – NVIDIA & Nebius](#10-ai-deep-dive--nvidia--nebius)
11. [Impact](#11-impact)
12. [Real-World Use Cases](#12-real-world-use-cases)
13. [Comparison](#13-comparison)
14. [Scalability](#14-scalability)
15. [Responsible AI and Ethics](#15-responsible-ai-and-ethics)
16. [Evaluation Criteria Alignment](#16-evaluation-criteria-alignment)
17. [Trade-offs](#17-trade-offs)
18. [Project Complexity Tiers](#18-project-complexity-tiers)
19. [Installation & Setup](#19-installation--setup)
20. [Why This Will Win](#20-why-this-will-win)
21. [Future Scope](#21-future-scope)
22. [FAQ](#22-faq)
23. [Lessons Learned](#23-lessons-learned)

---

## 1. The Problem
Most "AI assistants" today are purely reactive—they sit idle until you open a chat window and ask them a question. A real chief of staff doesn't wait for you to ask; they work *between* your check-ins. They read your inbox and calendar, decide what actually matters, and have a draft or a plan ready when you sit down. Furthermore, many cloud-based AI tools compromise on privacy or lock your data into a proprietary ecosystem.

## 2. The Solution
Vanguard is a proactive, single-user AI Chief-of-Staff that runs on your own Google account. It watches your communications in the background and surfaces what truly matters via a local SQLite memory that you control end-to-end. It proposes actions and drafts, but *never* sends an email or finalizes a calendar action without your explicit confirmation.

## 3. Innovation
Unlike traditional agent frameworks (like LangChain or AutoGen) that can become bloated, Vanguard relies on a **hand-rolled tool-calling loop** with plain Python functions. It leverages the power of **NVIDIA open models** via **Nebius Token Factory** to deliver precise, structured outputs in a completely autonomous background triage mode. It essentially operates as a continuous daemon (via APScheduler) rather than a simple request/response web app.

## 4. Features
* **Background Triage (Always-On):** Evaluates new emails and calendar changes every 15 minutes.
* **Proactive Drafting:** Prepares draft emails and suggested calendar resolutions without being prompted.
* **Semantic Memory:** Remembers your preferences and facts durably without needing a heavy external Vector DB.
* **Ad-Hoc Chat:** Ask "clear my afternoon" and watch the agent resolve conflicts on the fly.
* **User-in-the-loop Guardrails:** A dashboard where you manually "Accept", "Edit", or "Dismiss" flagged items.

## 5. User Journey
1. **Connect:** The user logs in and authorizes Google Gmail & Calendar.
2. **Leave it running:** The user closes the tab. Vanguard's background scheduler takes over.
3. **Review:** The user returns an hour later. The dashboard is populated with 3 critical flagged emails and 1 meeting conflict, each with a pre-written draft or proposed action.
4. **Approve:** The user reviews the drafts, clicks "Accept," and Vanguard finalizes the actions.
5. **Chat:** The user opens the chat tab and says, "Schedule a follow-up with Alice for next week," and Vanguard handles it based on their stored preferences.

## 6. System Architecture
Vanguard is a single FastAPI service (monolith).
* **Agent Loop:** The reasoning core talking to Nebius Token Factory.
* **Tool/Skill Registry:** Typed Python functions the model can call (Connectors + Memory).
* **Connectors:** Gmail/Calendar API wrappers.
* **Memory:** SQLite for durable facts, embeddings, and chat history.
* **Background Scheduler:** APScheduler job running the Agent Loop in triage mode.

## 7. Workflow & Orchestration
Two entry points drive the shared agent loop:
* **Chat Mode (User-initiated):** Input -> Agent Loop -> Streamed SSE Reply.
* **Triage Mode (Scheduler-initiated):** Check what's new -> Agent Loop -> Structured output written to `triage_items` database.

The loop enforces tool-calling iteratively (capped to prevent runaways) until a final message or `flag_item` tool call is produced.

## 8. Data Flow & State Management
* **Memory Facts:** `id | text | embedding (float32) | source | created_at`
* **Conversations:** Rolling per-session history for short-term continuity.
* **Triage Items:** The output queue (`pending`, `actioned`, `dismissed`).
State is persisted in a local SQLite file. Cosine similarity is calculated in Python (`numpy`) to match query embeddings against `memory_facts`.

## 9. Tech Stack
* **Backend:** Python 3.12+, FastAPI, APScheduler
* **Frontend:** Jinja2 templates, Vanilla JS, Tailwind CSS via CDN
* **Database:** SQLite (with numpy for vector search)
* **AI/Inference:** Nebius Token Factory (OpenAI-compatible endpoint)
* **Hosting:** Nebius AI Cloud (CPU instance)
* **Integrations:** Google Gmail API, Google Calendar API

## 10. AI Deep Dive – NVIDIA & Nebius
*(Note: adapted from the requested "Groq" template to reflect the actual hackathon stack)*
Vanguard uses an **NVIDIA Nemotron open model** hosted on **Nebius Token Factory**. 
* **Tool Calling Excellence:** The model acts as the routing engine, deciding whether to call `list_new_emails`, `search_memory`, or `flag_item`. 
* **Embeddings:** We use a Nebius embedding model to vectorize user preferences.
* **Resilience:** The agent loop is designed to catch tool execution errors (like an API 401) and feed them back as system messages, allowing the NVIDIA model to gracefully ask the user to re-authenticate rather than failing silently.

## 11. Impact
Vanguard gives individual contributors, founders, and managers their own private Chief of Staff. It saves hours of context-switching by bundling communication triage into single, actionable reviews, improving mental bandwidth and productivity.

## 12. Real-World Use Cases
* **The Busy Executive:** Automatically triages hundreds of daily emails, highlighting only urgent requests from key stakeholders with proposed replies.
* **The Freelancer:** Autonomously schedules meetings and finds free slots when clients ask for availability, respecting personal "do not disturb" memory facts.
* **The Engineer:** Protects deep-work time by flagging calendar conflicts and drafting polite reschedule requests automatically.

## 13. Comparison
| Feature | Traditional Chatbots (e.g., ChatGPT) | Vanguard |
| :--- | :--- | :--- |
| **Proactivity** | Reactive (waits for prompt) | Proactive (works in background) |
| **Integrations** | Generic plugins | Deep, continuous Google integration |
| **Memory** | Session-based | Durable, explicit semantic memory |
| **Execution** | Conversational | Autonomous Triage + Dashboards |

## 14. Scalability
Currently optimized as a local, single-user monolith using SQLite, the architecture is designed to scale:
* Connectors are abstracted, allowing easy addition of Slack or Notion.
* SQLite can be seamlessly swapped for PostgreSQL for multi-tenant deployments.
* The Agent Loop can easily transition to a distributed task queue (like Celery or Temporal) for heavy workloads.

## 15. Responsible AI and Ethics
* **Data Privacy:** Data remains in a local SQLite file controlled by the user. OAuth tokens are encrypted via Fernet.
* **Human-in-the-loop (Safety):** Vanguard is explicitly prevented from sending emails or finalizing events autonomously. Every action must be manually accepted via the dashboard.
* **Right to Forget:** True data erasure is implemented via database deletion, not just a policy statement.

## 16. Evaluation Criteria Alignment
* **Innovation:** Hand-rolled loop + continuous background triage instead of standard chat.
* **Technical Execution:** Seamless Nebius AI Cloud hosting and Token Factory API integration.
* **Practicality:** Solves a universally understood problem (inbox/calendar management).
* **NVIDIA Integration:** Heavy reliance on the tool-calling capabilities of NVIDIA's open models.

## 17. Trade-offs
* **SQLite over Vector DB:** Traded extreme scalability for simplicity, zero dependencies, and local data ownership.
* **No Agent Framework:** Traded the out-of-the-box features of LangChain/AutoGen for complete control over the tool-calling loop and error handling.
* **Single Tenant:** Traded immediate SaaS scalability for a highly focused, weekend-achievable single-user local deployment.

## 18. Project Complexity Tiers
1. **Tier 1 (Core):** Basic LLM chat and tool calling.
2. **Tier 2 (Advanced):** Integrating live Google APIs and local Semantic Memory.
3. **Tier 3 (Expert):** Asynchronous background scheduler autonomously driving the agent loop and populating a reactive UI dashboard. *(Vanguard operates here).*

## 19. Installation & Setup

### Prerequisites
* Python 3.12+
* Google Cloud Project (Gmail & Calendar API enabled, OAuth 2.0 Web Client ID)
* Nebius Token Factory API key

### Local run
```bash
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt

cp .env.example .env
# fill in .env: NEBIUS_API_KEY, GOOGLE_CLIENT_ID/SECRET, and a FERNET_KEY
# (generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")

uvicorn app.main:app --reload
```
Open http://localhost:8000, click **Connect Google**, and authorize. 

### Docker
```bash
docker build -t vanguard .
docker run --env-file .env -p 8000:8000 -v $(pwd)/data:/app/data vanguard
```

## 20. Why This Will Win
Vanguard perfectly captures the theme of a "Personal AI." It doesn't just wrap an LLM in a chat interface; it genuinely acts as a background agent. It makes smart architectural decisions (no bloated frameworks, local SQLite memory) to deliver a highly polished, production-like experience built entirely on Nebius and NVIDIA tech within a single weekend.

## 21. Future Scope
* **Multi-tenant Auth:** Allowing scalable SaaS deployments.
* **New Connectors:** Slack, Notion, Todoist, and GitHub integrations.
* **Mobile App:** Expanding the FastAPI backend to serve a React Native mobile application.
* **Local Offline Mode:** Supporting entirely local inference for maximum privacy.

## 22. FAQ
**Q: Does Vanguard send emails automatically?**
A: No. Vanguard only creates drafts. You must review and click "Accept" in the UI to send them.

**Q: Where is my data stored?**
A: In a local `data/` directory using SQLite. You own the file.

**Q: Do I need a Vector Database like Pinecone?**
A: No. We use numpy for brute-force cosine similarity against float32 blobs in SQLite, which is incredibly fast for single-user scales.

## 23. Lessons Learned
* **NVIDIA Tool Calling:** NVIDIA open models are exceptionally good at adhering to JSON schemas for function calling, making custom agent loops highly viable.
* **Simplicity Wins:** Avoiding massive frameworks like LangChain saved us hours of debugging hidden prompts and allowed us to build exactly the orchestration we needed.
* **State Management:** Storing the `triage_items` in a database rather than keeping them in the agent's context window prevents prompt bloat and saves tokens.

---
*Built with ❤️ for the Nebius x NVIDIA Hackathon.*

# Demo video script (under 3:00)

Recorded on the hosted demo, signed in as owner, after `scripts/seed_demo.py`.
Voice-over is spoken live and should explain how Nebius is used, which the rules require.
Timings are targets. Hide the browser bookmarks bar.

| Time | Screen | Voice-over |
|---|---|---|
| 0:00–0:12 | Today tab, three proposals | "I'm a solo founder. I'm the whole company's inbox. Chief is my chief of staff: it reads everything, watches the world for me, and hands me decisions written in my voice. Everything runs on Nebius." |
| 0:12–0:35 | Open the Acme card: citation chips, *Attachment: checkout-error.png*, the GitHub issue preview | "A customer emailed a screenshot. Nemotron 3.5 Super VL on Nebius Token Factory read the image: a 500 error after a coupon. It's turned that into a GitHub issue with repro steps." Press `a`. "Approved. Composio files it." Cut to the issue on GitHub (2s). |
| 0:35–0:50 | Hostly invoice card | "Same for a PDF invoice. Chief read the amount, the due date and the expired card, and proposes a Linear task." Approve. |
| 0:50–1:20 | Watchlist tab: targets and a recent story marked *Proposal made*; back to Today, the world card with the article citation and a linked commitment | "Chief also watches the companies I depend on. Tavily searches the news and extracts the article. Nemotron checks it against my commitments: open threads, meetings, issues. This story matters because I have a call with a customer about exactly this on Thursday. So the reply is already drafted." |
| 1:20–1:45 | Priya card: draft in the serif voice text, *Written in your voice (style:v3)*; press `e`, change one word, *Save as draft* | "And it writes like me. I edit one word and save it as a Gmail draft. That edit becomes training data. Judges in demo mode never train my voice." |
| 1:45–2:20 | Voice tab: chart of judge score and closeness, private dataset vs Enron, fine-tune jobs table | "Does it really sound like me? Every fifth reply is held out. For each, Chief writes a reply three ways: no voice, a style card with retrieved examples, and a LoRA fine-tune trained on Token Factory. Nemotron grades them blind against what I really sent. A version only goes live if it wins on both judge score and similarity. My mail stays private; the Enron benchmark is public, so anyone can reproduce it." |
| 2:20–2:40 | Chat: "What's on my plate before Thursday?" Reply streams in; a new proposal badge appears on Today | "I can ask it anything. Whatever it wants to do lands in Today for my approval. It can read and propose, but it can't act on its own. That line is in the architecture, not the prompt." |
| 2:40–2:55 | Header "Runs on Nebius · model · N calls" (hover for tokens); quick cut of README architecture diagram | "Token Factory for reasoning, vision, embeddings and fine-tuning. Nebius AI Cloud for hosting and the GPU evaluation. Composio for the apps, Tavily for the web." |
| 2:55–3:00 | Login page with the demo URL | "Chief. Try it at the link below." |

**Before recording:** run `scripts/smoke_live.py` (all PASS), click **Restore demo
proposals**, make sure there is at least one world proposal (run **Check the news**
the day before), and have a voice evaluation in the chart. Never show real
private email on screen.

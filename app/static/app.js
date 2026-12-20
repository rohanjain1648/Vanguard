"use strict";

const ROLE = document.body.dataset.role;
const OWNER = ROLE === "owner";
const EMAIL_ACTIONS = new Set(["email.draft", "email.send"]);
const TEXT_FIELD = { "email.draft": "body", "email.send": "body", "slack.post_message": "text" };
const SOURCE_NAMES = { world: "World", inbox: "Inbox", slack: "Slack", github: "GitHub", brief: "Brief", calendar: "Calendar", chat: "Chat" };

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.body !== undefined) {
    init.method = opts.method || "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, init);
  if (res.status === 401) { location.href = "/login"; throw new Error("Signed out"); }
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const detail = data && data.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${res.status})`);
  }
  return data;
}

let toastTimer;
function toast(message, bad = false) {
  const t = $("#toast");
  t.textContent = message;
  t.classList.toggle("bad", bad);
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 4200);
}

/* ---------- tabs ---------- */
const loaders = {};
function showTab(name) {
  if (!$(`#panel-${name}`)) name = "today";
  $$(".tabs button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
  $$(".panel").forEach(p => { p.hidden = p.id !== `panel-${name}`; });
  if (location.hash.slice(1) !== name) history.replaceState(null, "", `#${name}`);
  if (loaders[name]) loaders[name]();
}
$$(".tabs button").forEach(b => b.addEventListener("click", () => showTab(b.dataset.tab)));
window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));

/* ---------- usage ---------- */
async function loadUsage() {
  try {
    const u = await api("/api/usage");
    $("#usage-calls").textContent = u.calls;
    $("#usage").title = `${u.prompt_tokens} prompt + ${u.completion_tokens} completion tokens on Token Factory; ` +
      `${u.tavily_credits_today}/${u.tavily_daily_cap} Tavily credits today`;
  } catch { /* header stays as rendered */ }
}

/* ---------- today: the queue ---------- */
let queue = [];
let selected = 0;
let statusFilter = "pending";

function citation(c) {
  const label = c.label || c.url || "source";
  const safe = typeof c.url === "string" && /^https?:\/\//i.test(c.url);
  return el("li", { title: label }, safe ? el("a", { href: c.url, target: "_blank", rel: "noopener" }, label) : label);
}

function resultLine(p) {
  const r = p.result;
  if (!r) return null;
  if (r.acknowledged) return el("p", { class: "result" }, "Read and filed.");
  const bits = [];
  if (r.notice) bits.push(r.notice);
  if (r.ok) bits.push(p.toolkit_action === "email.draft" ? "Draft saved in Gmail." : "Done.");
  else if (r.error) bits.push(`Didn't go through: ${r.error}`);
  return el("p", { class: `result${r.ok ? "" : " bad"}` }, bits.join(" "));
}

function renderSlip(p, index) {
  const draftField = TEXT_FIELD[p.toolkit_action];
  const draftText = p.edited_draft_text || p.draft_text;
  const pending = p.status === "pending";
  const failed = p.status === "failed";
  const isEmail = EMAIL_ACTIONS.has(p.toolkit_action);

  const body = el("div", { class: "slip-body" },
    el("h3", { class: "slip-title" }, p.title),
    p.why ? el("p", { class: "slip-why" }, p.why) : null,
    p.seed ? el("p", { class: "voice-tag" }, "Demo scenario: pre-written, not generated live") : null,
    Array.isArray(p.citations) && p.citations.length ? el("ul", { class: "cites", "aria-label": "Sources" }, p.citations.map(citation)) : null,
    p.preview_text ? el("p", { class: "preview" }, p.preview_text) : null,
  );

  let draftBox = null;
  if (draftField && draftText) {
    draftBox = el("div", { class: "draft", "data-draft": "" }, draftText);
    body.append(draftBox);
    if (p.voice_version && p.voice_version !== "none") {
      body.append(el("p", { class: "voice-tag" }, `Written in your voice (${p.voice_version})`));
    }
  }

  let argsBox = null;
  if (p.kind === "action" && p.arguments && (pending || failed)) {
    const shown = Object.assign({}, p.edited_arguments || p.arguments);
    if (draftField) delete shown[draftField];
    argsBox = el("textarea", { class: "args-edit", spellcheck: "false", "aria-label": "Action details (JSON)" },
      JSON.stringify(shown, null, 2));
    body.append(el("details", { class: "advanced" }, el("summary", {}, "Details"), argsBox));
  }

  const slip = el("article", { class: "slip", "data-id": p.id, tabindex: "-1" },
    el("div", { class: "spine", "data-source": p.source }, SOURCE_NAMES[p.source] || p.source), body);

  const getEdits = () => {
    const edits = {};
    const ta = $(".draft-edit", slip);
    if (ta && ta.value.trim() !== (draftText || "").trim()) edits.edited_draft = ta.value;
    if (argsBox) {
      let parsed;
      try { parsed = JSON.parse(argsBox.value || "{}"); }
      catch { throw new Error("The details aren't valid JSON. Fix them or close Details and try again."); }
      const original = Object.assign({}, p.edited_arguments || p.arguments);
      if (draftField) delete original[draftField];
      if (JSON.stringify(parsed) !== JSON.stringify(original)) {
        if (draftField) parsed[draftField] = edits.edited_draft || draftText || "";
        edits.edited_arguments = parsed;
      }
    }
    return edits;
  };

  const act = async (button, path, payload, done) => {
    const buttons = $$("button", slip);
    buttons.forEach(b => { b.disabled = true; });
    try {
      const out = await api(path, { body: payload });
      toast(done(out));
      await loadQueue();
      loadUsage();
    } catch (err) {
      toast(err.message, true);
      buttons.forEach(b => { b.disabled = false; });
    }
  };

  const approve = (mode) => {
    let edits;
    try { edits = getEdits(); } catch (err) { toast(err.message, true); return; }
    act(null, `/api/proposals/${p.id}/approve`, Object.assign({ mode }, edits), out => {
      const r = out.result || {};
      if (r.notice) return r.notice;
      if (out.status === "failed") return `Didn't go through: ${r.error || "unknown error"}. It's under Failed; you can retry.`;
      if (r.acknowledged) return "Filed.";
      return mode === "send" ? "Sent." : isEmail ? "Draft saved in Gmail." : "Done.";
    });
  };

  const actions = el("div", { class: "actions" });
  if (pending) {
    if (p.kind === "brief") {
      actions.append(el("button", { class: "btn btn-primary", "data-act": "approve", onclick: () => approve(null) }, "Mark as read"));
    } else if (isEmail) {
      actions.append(
        el("button", { class: "btn btn-primary", "data-act": "approve", onclick: () => approve("draft") }, "Save as draft"),
        el("button", { class: "btn", "data-act": "send", onclick: () => approve("send") }, "Send now"));
    } else {
      actions.append(el("button", { class: "btn btn-primary", "data-act": "approve", onclick: () => approve(null) }, "Approve"));
    }
    if (draftBox) actions.append(el("button", { class: "btn btn-quiet", "data-act": "edit", onclick: () => startEdit(slip) }, "Edit"));
    const reason = el("input", { type: "text", placeholder: "Why not? (optional, helps Chief learn)", "aria-label": "Reason for dismissing", hidden: true });
    const dismiss = el("button", { class: "btn btn-quiet", "data-act": "dismiss" }, "Dismiss");
    dismiss.addEventListener("click", () => {
      if (reason.hidden) { reason.hidden = false; reason.focus(); dismiss.textContent = "Confirm dismiss"; return; }
      act(dismiss, `/api/proposals/${p.id}/dismiss`, { reason: reason.value || null }, () => "Dismissed.");
    });
    reason.addEventListener("keydown", e => { if (e.key === "Enter") dismiss.click(); if (e.key === "Escape") slip.focus(); });
    actions.append(dismiss, reason);
  } else if (failed) {
    actions.append(
      el("button", { class: "btn btn-primary", onclick: () => act(null, `/api/proposals/${p.id}/retry`, {}, o => o.status === "executed" ? "Done." : "Still failing.") }, "Retry"),
      el("button", { class: "btn btn-quiet", onclick: () => act(null, `/api/proposals/${p.id}/dismiss`, { reason: "gave up after failure" }, () => "Dismissed.") }, "Dismiss"));
  }
  body.append(actions);
  const line = resultLine(p);
  if (line) body.append(line);
  if (index === selected) slip.classList.add("selected");
  slip.addEventListener("click", e => { if (!e.target.closest("button, a, textarea, input, summary")) select(index); });
  return slip;
}

function startEdit(slip) {
  const box = $("[data-draft]", slip);
  if (!box) return;
  const ta = el("textarea", { class: "draft-edit", "aria-label": "Draft" }, box.textContent);
  ta.value = box.textContent;
  box.replaceWith(ta);
  ta.focus();
  const btn = $('[data-act="edit"]', slip);
  if (btn) btn.remove();
}

function select(i) {
  if (!queue.length) return;
  selected = Math.max(0, Math.min(queue.length - 1, i));
  $$(".slip").forEach((s, idx) => s.classList.toggle("selected", idx === selected));
  const s = $$(".slip")[selected];
  if (s) { s.focus({ preventScroll: true }); s.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
}

const EMPTY = {
  pending: "Nothing waiting on you. Chief checks your inbox every 15 minutes and the news every few hours.",
  executed: "Nothing approved yet.",
  failed: "Nothing failed.",
  dismissed: "Nothing dismissed.",
};

async function loadQueue() {
  const box = $("#queue");
  try {
    const data = await api(`/api/proposals?status=${statusFilter}`);
    const before = new Set(queue.map(p => p.id));
    queue = data.items;
    $("#count-pending").textContent = data.counts.pending || "";
    selected = Math.min(selected, Math.max(0, queue.length - 1));
    box.replaceChildren(...(queue.length ? queue.map(renderSlip) : [el("p", { class: "empty" }, EMPTY[statusFilter])]));
    if (before.size) $$(".slip").forEach(s => { if (!before.has(Number(s.dataset.id))) s.classList.add("arrived"); });
  } catch (err) {
    box.replaceChildren(el("p", { class: "result bad" }, `Couldn't load proposals: ${err.message}`));
  }
}
loaders.today = loadQueue;

$$(".filter .chip").forEach(chip => chip.addEventListener("click", () => {
  statusFilter = chip.dataset.status;
  $(".queue-head h1").textContent = { pending: "Waiting on you", executed: "Done", failed: "Failed", dismissed: "Dismissed" }[statusFilter];
  $$(".filter .chip").forEach(c => c.setAttribute("aria-pressed", String(c === chip)));
  selected = 0;
  loadQueue();
}));

document.addEventListener("keydown", e => {
  if ($("#panel-today").hidden || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.closest("input, textarea, select")) return;
  const slip = $$(".slip")[selected];
  const press = act => { const b = slip && $(`[data-act="${act}"]`, slip); if (b) { e.preventDefault(); b.click(); } };
  switch (e.key) {
    case "j": e.preventDefault(); select(selected + 1); break;
    case "k": e.preventDefault(); select(selected - 1); break;
    case "a": press("approve"); break;
    case "e": if (slip) { e.preventDefault(); startEdit(slip); } break;
    case "d": press("dismiss"); break;
  }
});

/* owner-only: sweeps and demo reset (elements exist only for the owner) */
$$("[data-sweep]").forEach(b => b.addEventListener("click", async () => {
  b.disabled = true;
  try {
    await api(`/api/sweeps/${b.dataset.sweep}/run`, { body: {} });
    toast(`${b.textContent} started. New proposals appear here when it's done.`);
    setTimeout(loadQueue, 8000);
  } catch (err) { toast(err.message, true); }
  finally { setTimeout(() => { b.disabled = false; }, 3000); }
}));
const resetBtn = $("#demo-reset");
if (resetBtn) resetBtn.addEventListener("click", async () => {
  try {
    const out = await api("/api/demo/reset", { body: {} });
    toast(`Restored ${out.seed_proposals} demo proposals.`);
    loadQueue();
  } catch (err) { toast(err.message, true); }
});

/* ---------- watchlist ---------- */
async function loadWatchlist() {
  try {
    const data = await api("/api/watchlist");
    const by = { suggested: [], active: [], muted: [] };
    data.targets.forEach(t => (by[t.status] || by.active).push(t));
    const row = t => {
      const buttons = [];
      if (t.status !== "active") buttons.push(el("button", { class: "btn", onclick: () => setTarget(t.id, "active") }, t.status === "suggested" ? "Watch" : "Unmute"));
      if (t.status !== "muted") buttons.push(el("button", { class: "btn btn-quiet", onclick: () => setTarget(t.id, "muted") }, "Mute"));
      return el("li", {},
        el("div", { class: "grow" }, el("div", {}, t.name), el("div", { class: "sub" }, [t.kind, t.reason].filter(Boolean).join(": "))),
        ...buttons);
    };
    for (const k of Object.keys(by)) {
      $(`#targets-${k}`).replaceChildren(...(by[k].length ? by[k].map(row)
        : [el("li", {}, el("span", { class: "empty" }, k === "suggested" ? "No suggestions right now." : k === "active" ? "Not watching anything yet. Add a company above." : "Nothing muted."))]));
    }
    $("#signals").replaceChildren(...(data.signals.length ? data.signals.map(s => {
      const j = s.judgement || {};
      const safe = /^https?:\/\//i.test(s.url || "");
      return el("li", {},
        el("div", { class: "grow" },
          safe ? el("a", { href: s.url, target: "_blank", rel: "noopener" }, s.title || s.url) : (s.title || s.url),
          el("div", { class: "sub" }, `${s.target}${j.why ? `: ${j.why}` : ""}`)),
        s.proposal_id ? el("span", { class: "pill on" }, "Proposal made") : el("span", { class: "pill" }, j.relevant ? "Relevant" : "Not relevant"));
    }) : [el("li", {}, el("span", { class: "empty" }, "No stories yet. The news check runs every few hours."))]));
  } catch (err) { toast(err.message, true); }
}
async function setTarget(id, status) {
  try { await api(`/api/watchlist/${id}/status`, { body: { status } }); loadWatchlist(); }
  catch (err) { toast(err.message, true); }
}
loaders.watchlist = loadWatchlist;
$("#add-target").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target;
  try {
    await api("/api/watchlist", { body: { name: f.name.value.trim(), kind: f.kind.value } });
    toast(`Watching ${f.name.value.trim()}.`);
    f.reset();
    loadWatchlist();
  } catch (err) { toast(err.message, true); }
});
const suggestBtn = $("#suggest");
if (suggestBtn) suggestBtn.addEventListener("click", async () => {
  try { const out = await api("/api/watchlist/suggest", { body: {} }); toast(`${out.created} new suggestions.`); loadWatchlist(); }
  catch (err) { toast(err.message, true); }
});

/* ---------- voice ---------- */
const CANDIDATE_NAMES = { baseline: "No voice", style_card: "Style card + examples", finetuned: "Fine-tuned (LoRA)" };
const METRICS = [
  { key: "judge_mean", label: "Judge score (1–5)", max: 5, color: "#2440B8" },
  { key: "cosine_mean", label: "Closeness to real reply (0–1)", max: 1, color: "#9AA6C9" },
];

function voiceChart(evals) {
  const box = $("#voice-chart");
  if (!evals.length) {
    box.replaceChildren(el("p", { class: "empty" }, OWNER
      ? "No evaluation yet. Pick a dataset below and run one: it scores each voice on held-out replies."
      : "No evaluation has been run yet."));
    $("#voice-legend").replaceChildren();
    return;
  }
  const groups = [];
  const byDs = {};
  evals.forEach(r => { (byDs[r.dataset] = byDs[r.dataset] || []).push(r); });
  Object.entries(byDs).forEach(([ds, rows]) => rows.forEach(r => groups.push({ ds, r })));
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, attrs, text) => {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const W = 860, H = 280, left = 44, right = 44, bottom = 64, top = 16, plotH = H - bottom - top;
  const slot = (W - left - right) / groups.length, barW = Math.min(34, slot / 3.2);
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Voice evaluation: judge score and closeness per voice and dataset" });
  [0, 0.2, 0.4, 0.6, 0.8, 1].forEach(f => {
    const y = top + plotH * (1 - f);
    svg.append(s("line", { x1: left, x2: W - right, y1: y, y2: y, stroke: "#E2DDD2" }));
    svg.append(s("text", { x: left - 8, y: y + 4, "text-anchor": "end", "font-size": 11, fill: "#2440B8" }, String(Math.round(f * 5))));
    svg.append(s("text", { x: W - right + 8, y: y + 4, "font-size": 11, fill: "#5E6675" }, f.toFixed(1)));
  });
  let lastDs = null;
  groups.forEach((g, i) => {
    const cx = left + slot * i + slot / 2;
    METRICS.forEach((m, j) => {
      const v = Number(g.r[m.key]);
      if (!isFinite(v)) return;
      const h = plotH * Math.max(0, Math.min(1, v / m.max));
      const x = cx - barW + j * barW;
      const rect = s("rect", { x, y: top + plotH - h, width: barW - 3, height: h, rx: 2, fill: m.color });
      rect.append(s("title", {}, `${CANDIDATE_NAMES[g.r.candidate] || g.r.candidate}, ${g.ds}: ${m.label} ${v.toFixed(2)} (n=${g.r.n})`));
      svg.append(rect);
      svg.append(s("text", { x: x + (barW - 3) / 2, y: top + plotH - h - 4, "text-anchor": "middle", "font-size": 10.5, fill: "#1C2230" }, v.toFixed(2)));
    });
    svg.append(s("text", { x: cx, y: H - bottom + 18, "text-anchor": "middle", "font-size": 12, fill: "#1C2230" }, CANDIDATE_NAMES[g.r.candidate] || g.r.candidate));
    if (g.ds !== lastDs) {
      svg.append(s("text", { x: left + slot * i + 4, y: H - 14, "font-size": 12, "font-weight": 600, fill: "#5E6675" }, g.ds));
      if (lastDs !== null) svg.append(s("line", { x1: left + slot * i, x2: left + slot * i, y1: top, y2: H - 8, stroke: "#C9C3B6", "stroke-dasharray": "3 3" }));
      lastDs = g.ds;
    }
  });
  box.replaceChildren(svg);
  $("#voice-legend").replaceChildren(...METRICS.map(m => el("span", {}, el("span", { class: "swatch", style: `background:${m.color}` }), m.label)),
    el("span", {}, "Left axis: judge score. Right axis: closeness."));
}

async function loadVoice() {
  try {
    const v = await api("/api/voice");
    voiceChart(v.evals);
    $("#voice-datasets").replaceChildren(...v.datasets.map(d => el("div", {},
      el("h2", {}, d.dataset),
      el("p", { class: "sub" }, `${d.counts.total} replies: ${d.counts.train} to learn from, ${d.counts.test} held back for scoring. ` +
        (d.counts.total ? `Live voice: ${CANDIDATE_NAMES[d.active] || d.active}.` : "Import sent mail to start.")),
      d.style_card ? el("div", { class: "card-text" }, d.style_card.text) : el("p", { class: "empty" }, "No style card yet."))));
    const models = v.models;
    $("#voice-models").replaceChildren(models.length ? el("table", {},
      el("thead", {}, el("tr", {}, ["Dataset", "Base model", "Status", "Fine-tuned model", "Started"].map(h => el("th", {}, h)))),
      el("tbody", {}, models.map(m => el("tr", {},
        el("td", {}, m.dataset), el("td", {}, m.base_model), el("td", {}, m.status),
        el("td", {}, m.fine_tuned_model || "—"), el("td", {}, (m.created_at || "").slice(0, 16).replace("T", " "))))))
      : el("p", { class: "empty" }, `No fine-tuning jobs yet. A job needs at least ${v.min_train_for_finetune} replies to learn from.`));
    const sel = $("#voice-dataset");
    if (sel) {
      const current = sel.value || v.default_dataset;
      sel.replaceChildren(...v.datasets.map(d => el("option", { value: d.dataset, selected: d.dataset === current }, d.dataset)));
    }
  } catch (err) { toast(err.message, true); }
}
loaders.voice = loadVoice;

function voiceAction(id, path, msg) {
  const b = $(id);
  if (!b) return;
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { const out = await api(path, { body: { dataset: $("#voice-dataset").value } }); toast(msg(out)); setTimeout(loadVoice, 1500); }
    catch (err) { toast(err.message, true); }
    finally { b.disabled = false; }
  });
}
voiceAction("#voice-style", "/api/voice/style-card", o => `Style card v${o.version} built.`);
voiceAction("#voice-eval", "/api/voice/eval", o => `Evaluation started on ${o.dataset}. Results appear here in a few minutes.`);
voiceAction("#voice-finetune", "/api/voice/finetune", o => `Fine-tune job ${o.job_id} started on Token Factory.`);

/* ---------- chat ---------- */
let chatSession = sessionStorage.getItem("chief-chat") || null;
$("#chat-form").addEventListener("submit", async e => {
  e.preventDefault();
  const input = $("#chat-input");
  const text = input.value.trim();
  if (!text) return;
  const log = $("#chat-log");
  const empty = $(".empty", log);
  if (empty) empty.remove();
  log.append(el("div", { class: "msg you" }, text));
  input.value = "";
  const pending = el("div", { class: "msg chief" }, "Thinking…");
  log.append(pending);
  pending.scrollIntoView({ block: "nearest" });
  try {
    const out = await api("/api/chat", { body: { message: text, session_id: chatSession } });
    chatSession = out.session_id;
    sessionStorage.setItem("chief-chat", chatSession);
    pending.textContent = out.reply || "(no reply)";
    loadUsage();
    api("/api/proposals?status=pending").then(d => { $("#count-pending").textContent = d.counts.pending || ""; }).catch(() => {});
  } catch (err) {
    pending.className = "msg err";
    pending.textContent = err.message;
  }
});
$("#chat-input").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); }
});

/* ---------- connections ---------- */
const TOOLKIT_NAMES = { gmail: "Gmail", googlecalendar: "Google Calendar", slack: "Slack", github: "GitHub", linear: "Linear" };
async function loadConnections() {
  try {
    const data = await api("/api/connections");
    $("#connections").replaceChildren(...Object.entries(data.status).map(([tk, st]) => {
      const on = st === "active";
      return el("li", {},
        el("div", { class: "grow" }, TOOLKIT_NAMES[tk] || tk),
        el("span", { class: `pill${on ? " on" : ""}` }, on ? "Connected" : st === "error" ? "Can't reach Composio" : "Not connected"),
        OWNER ? el("a", { class: "btn", href: `/connections/${tk}/connect` }, on ? "Reconnect" : "Connect") : null);
    }));
  } catch (err) { toast(err.message, true); }
}
loaders.connections = loadConnections;

/* ---------- boot ---------- */
loadUsage();
showTab(location.hash.slice(1) || "today");
if (location.hash.slice(1) !== "today") loadQueue();
setInterval(() => { if (!document.hidden && !$("#panel-today").hidden && !document.activeElement.closest("textarea, input")) loadQueue(); }, 60000);

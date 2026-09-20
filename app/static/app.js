const dashboardView = document.getElementById("view-dashboard");
const chatView = document.getElementById("view-chat");
const tabDashboard = document.getElementById("tab-dashboard");
const tabChat = document.getElementById("tab-chat");

function activateTab(name) {
  const isDashboard = name === "dashboard";
  dashboardView.classList.toggle("hidden", !isDashboard);
  chatView.classList.toggle("hidden", isDashboard);
  tabDashboard.className = `px-4 py-2 rounded-md text-sm ${isDashboard ? "bg-slate-900 text-white" : "bg-slate-200"}`;
  tabChat.className = `px-4 py-2 rounded-md text-sm ${!isDashboard ? "bg-slate-900 text-white" : "bg-slate-200"}`;
}
tabDashboard.addEventListener("click", () => activateTab("dashboard"));
tabChat.addEventListener("click", () => activateTab("chat"));

// ---- Dashboard: poll pending triage items ----
const triageList = document.getElementById("triage-list");
const triageEmpty = document.getElementById("triage-empty");

function renderTriageItem(item) {
  const el = document.createElement("div");
  el.className = "bg-white border border-slate-200 rounded-lg p-4";
  el.innerHTML = `
    <div class="flex items-start justify-between gap-4">
      <div>
        <p class="font-medium">${escapeHtml(item.subject)}</p>
        <p class="text-sm text-slate-500 mt-1">${escapeHtml(item.reason)}</p>
        <p class="text-sm text-slate-700 mt-2"><span class="font-medium">Suggested:</span> ${escapeHtml(item.suggested_action)}</p>
      </div>
      <div class="flex flex-col gap-2 shrink-0">
        <button data-action="accept" data-id="${item.id}" class="text-xs px-3 py-1 rounded-md bg-emerald-600 text-white">Accept</button>
        <button data-action="dismiss" data-id="${item.id}" class="text-xs px-3 py-1 rounded-md bg-slate-200">Dismiss</button>
      </div>
    </div>`;
  return el;
}

async function refreshTriage() {
  try {
    const res = await fetch("/api/triage?status=pending");
    const items = await res.json();
    triageList.innerHTML = "";
    triageEmpty.classList.toggle("hidden", items.length > 0);
    for (const item of items) triageList.appendChild(renderTriageItem(item));
  } catch (e) {
    console.error("Failed to refresh triage list", e);
  }
}

triageList.addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-action]");
  if (!btn) return;
  const { action, id } = btn.dataset;
  await fetch(`/api/triage/${id}/${action}`, { method: "POST" });
  refreshTriage();
});

refreshTriage();
setInterval(refreshTriage, 30000);

// ---- Chat ----
const chatLog = document.getElementById("chat-log");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
let sessionId = localStorage.getItem("chief_session_id") || null;

function appendMessage(role, text) {
  const el = document.createElement("div");
  const isUser = role === "user";
  el.className = `max-w-[80%] px-3 py-2 rounded-lg text-sm ${isUser ? "bg-slate-900 text-white ml-auto" : "bg-white border border-slate-200"}`;
  el.textContent = text;
  chatLog.appendChild(el);
  chatLog.scrollTop = chatLog.scrollHeight;
}

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = chatInput.value.trim();
  if (!message) return;
  appendMessage("user", message);
  chatInput.value = "";

  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message }),
  });
  const data = await res.json();
  sessionId = data.session_id;
  localStorage.setItem("chief_session_id", sessionId);
  appendMessage("assistant", data.reply);
});

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

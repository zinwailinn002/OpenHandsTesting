// ===== Personal Assistant – frontend =====

const $ = (id) => document.getElementById(id);
const messagesEl = $("messages");
const input = $("input");
const sendBtn = $("send");

let conversationId = null;
let busy = false;
let currentTab = "todos";

// Friendly labels for tool activity
const TOOL_LABELS = {
  add_note: "📝 မှတ်စု သိမ်းနေတယ်",
  search_notes: "📝 မှတ်စု ရှာနေတယ်",
  delete_note: "📝 မှတ်စု ဖျက်နေတယ်",
  add_todo: "✅ Todo ထည့်နေတယ်",
  list_todos: "✅ Todo စာရင်း ကြည့်နေတယ်",
  update_todo: "✅ Todo ပြင်နေတယ်",
  delete_todo: "✅ Todo ဖျက်နေတယ်",
  add_transaction: "💰 ငွေစာရင်း မှတ်နေတယ်",
  list_transactions: "💰 ငွေစာရင်း ကြည့်နေတယ်",
  finance_summary: "💰 စုစုပေါင်း တွက်နေတယ်",
  delete_transaction: "💰 ငွေစာရင်း ဖျက်နေတယ်",
  web_search: "🔍 Web မှာ ရှာနေတယ်",
  read_webpage: "🌐 Webpage ဖတ်နေတယ်",
  gmail_search: "📧 Email ရှာနေတယ်",
  gmail_read: "📧 Email ဖတ်နေတယ်",
  gmail_create_draft: "📧 Email draft ရေးနေတယ်",
  gmail_send_draft: "📤 Email ပို့နေတယ်",
  calendar_list_events: "📅 Calendar ကြည့်နေတယ်",
  calendar_create_event: "📅 Event ထည့်နေတယ်",
  calendar_delete_event: "📅 Event ဖျက်နေတယ်",
};

// ---------- Small, safe Markdown renderer ----------

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function inline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
}

function renderMarkdown(src) {
  const lines = escapeHtml(src).split("\n");
  let html = "";
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith("```")) {
      let code = "";
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code += lines[i++] + "\n";
      i++;
      html += `<pre><code>${code}</code></pre>`;
    } else if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || "")) {
      const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
      html += "<table><tr>" + cells(line).map((c) => `<th>${c}</th>`).join("") + "</tr>";
      i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        html += "<tr>" + cells(lines[i++]).map((c) => `<td>${c}</td>`).join("") + "</tr>";
      }
      html += "</table>";
    } else if (/^\s*([-*]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      html += ordered ? "<ol>" : "<ul>";
      while (i < lines.length && /^\s*([-*]|\d+\.)\s+/.test(lines[i])) {
        html += `<li>${inline(lines[i++].replace(/^\s*([-*]|\d+\.)\s+/, ""))}</li>`;
      }
      html += ordered ? "</ol>" : "</ul>";
    } else if (/^#{1,6}\s/.test(line)) {
      html += `<h3>${inline(line.replace(/^#+\s/, ""))}</h3>`;
      i++;
    } else if (line.trim() === "") {
      i++;
    } else {
      let para = line;
      i++;
      while (i < lines.length && lines[i].trim() !== "" && !/^(\s*([-*]|\d+\.)\s|#|```|\s*\|)/.test(lines[i])) {
        para += "<br>" + lines[i++];
      }
      html += `<p>${inline(para)}</p>`;
    }
  }
  return html;
}

// ---------- Chat display ----------

function hideWelcome() {
  const w = $("welcome");
  if (w) w.style.display = "none";
}

function addMessage(role, content) {
  hideWelcome();
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  if (role === "assistant") div.innerHTML = renderMarkdown(content);
  else div.textContent = content;
  messagesEl.appendChild(div);
  scrollDown();
  return div;
}

function addToolChip(name) {
  hideWelcome();
  const chip = document.createElement("div");
  chip.className = "tool-chip";
  chip.textContent = TOOL_LABELS[name] || `🔧 ${name}`;
  messagesEl.appendChild(chip);
  scrollDown();
  return chip;
}

function scrollDown() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function resetChat() {
  messagesEl.querySelectorAll(".msg, .tool-chip, .typing").forEach((el) => el.remove());
  $("welcome").style.display = "";
}

// ---------- Sending ----------

async function send(text) {
  if (busy || !text.trim()) return;
  busy = true;
  sendBtn.disabled = true;
  addMessage("user", text);
  input.value = "";
  autoGrow();

  const typing = document.createElement("div");
  typing.className = "typing";
  typing.textContent = "စဉ်းစားနေတယ်";
  messagesEl.appendChild(typing);
  scrollDown();

  const pendingChips = {};
  let changedData = false;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, conversation_id: conversationId }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    // Read newline-delimited JSON events as they arrive
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.type === "conversation") {
          conversationId = ev.id;
        } else if (ev.type === "tool_call") {
          pendingChips[ev.name] = addToolChip(ev.name);
          messagesEl.appendChild(typing); // keep the indicator at the bottom
          if (!/^(list_|search_|finance_summary|web_|read_|gmail_search|gmail_read|calendar_list)/.test(ev.name)) {
            changedData = true;
          }
        } else if (ev.type === "tool_result") {
          if (!ev.ok && pendingChips[ev.name]) pendingChips[ev.name].classList.add("fail");
        } else if (ev.type === "message") {
          if (ev.content) messagesEl.insertBefore(addMessage("assistant", ev.content), typing);
        } else if (ev.type === "error") {
          messagesEl.insertBefore(addMessage("error", "⚠️ " + ev.message), typing);
        }
        scrollDown();
      }
    }
  } catch (e) {
    addMessage("error", "⚠️ " + e.message);
  } finally {
    typing.remove();
    busy = false;
    sendBtn.disabled = false;
    input.focus();
    loadConversations();
    if (changedData) loadPanel();
  }
}

$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  send(input.value);
});

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    send(input.value);
  }
});

function autoGrow() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}
input.addEventListener("input", autoGrow);

document.querySelectorAll(".suggestions button").forEach((b) =>
  b.addEventListener("click", () => send(b.textContent))
);

// ---------- Conversations sidebar ----------

async function loadConversations() {
  const list = await fetch("/api/conversations").then((r) => r.json());
  const ul = $("conversations");
  ul.innerHTML = "";
  for (const c of list) {
    const li = document.createElement("li");
    if (c.id === conversationId) li.classList.add("active");
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = c.title;
    const del = document.createElement("button");
    del.className = "del";
    del.textContent = "✕";
    del.title = "ဖျက်မယ်";
    del.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm("ဒီ chat ကို ဖျက်မှာ သေချာလား?")) return;
      await fetch(`/api/conversations/${c.id}`, { method: "DELETE" });
      if (c.id === conversationId) newChat();
      loadConversations();
    });
    li.append(title, del);
    li.addEventListener("click", () => openConversation(c.id));
    ul.appendChild(li);
  }
}

async function openConversation(id) {
  if (busy) return;
  conversationId = id;
  resetChat();
  const msgs = await fetch(`/api/conversations/${id}`).then((r) => r.json());
  for (const m of msgs) {
    if (m.role === "tool") addToolChip(m.name);
    else addMessage(m.role, m.content);
  }
  $("sidebar").classList.remove("open");
  loadConversations();
}

function newChat() {
  if (busy) return;
  conversationId = null;
  resetChat();
  $("sidebar").classList.remove("open");
  loadConversations();
  input.focus();
}
$("new-chat").addEventListener("click", newChat);

// ---------- Dashboard panel ----------

const fmt = (n) => Number(n || 0).toLocaleString("en-US");

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

async function loadPanel() {
  const body = $("tab-body");
  try {
    if (currentTab === "todos") renderTodos(body, await fetch("/api/todos").then((r) => r.json()));
    if (currentTab === "finance") renderFinance(body, await fetch("/api/finance").then((r) => r.json()));
    if (currentTab === "notes") renderNotes(body, await fetch("/api/notes").then((r) => r.json()));
  } catch (e) {
    body.innerHTML = "";
    body.appendChild(el("p", "empty", "Load မရပါ: " + e.message));
  }
}

function renderTodos(body, todos) {
  body.innerHTML = "";
  if (!todos.length) return body.appendChild(el("p", "empty", "လုပ်စရာ မရှိပါ 🎉"));
  for (const t of todos) {
    const row = el("div", "item");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.title = "ပြီးပြီ";
    cb.addEventListener("change", async () => {
      await fetch(`/api/todos/${t.id}/done`, { method: "POST" });
      loadPanel();
    });
    const grow = el("div", "grow");
    grow.appendChild(el("div", t.priority === "high" ? "prio-high" : "", t.text));
    if (t.due_date) grow.appendChild(el("div", "meta", "⏰ " + t.due_date));
    row.append(cb, grow);
    body.appendChild(row);
  }
}

function renderFinance(body, data) {
  body.innerHTML = "";
  const s = data.summary;
  body.appendChild(el("div", "section-title", `${data.month} (${s.currency})`));
  const stats = el("div", "stats");
  for (const [label, value] of [["ဝင်ငွေ", s.income], ["ထွက်ငွေ", s.expense], ["လက်ကျန်", s.balance]]) {
    const st = el("div", "stat");
    st.append(el("div", "label", label), el("div", "value", fmt(value)));
    stats.appendChild(st);
  }
  body.appendChild(stats);

  if (s.expenses_by_category.length) {
    body.appendChild(el("div", "section-title", "အမျိုးအစားအလိုက် ထွက်ငွေ"));
    const max = Math.max(...s.expenses_by_category.map((c) => c.total));
    for (const c of s.expenses_by_category) {
      const row = el("div", "item");
      const grow = el("div", "grow");
      grow.appendChild(el("div", "", c.category));
      const bar = el("div", "bar");
      const fill = el("span");
      fill.style.width = (c.total / max) * 100 + "%";
      bar.appendChild(fill);
      grow.appendChild(bar);
      row.append(grow, el("div", "amount-expense", fmt(c.total)));
      body.appendChild(row);
    }
  }

  body.appendChild(el("div", "section-title", "နောက်ဆုံး မှတ်တမ်းများ"));
  if (!data.recent.length) body.appendChild(el("p", "empty", "မှတ်တမ်း မရှိသေးပါ"));
  for (const t of data.recent) {
    const row = el("div", "item");
    const grow = el("div", "grow");
    grow.appendChild(el("div", "", t.description || t.category));
    grow.appendChild(el("div", "meta", `${t.date} · ${t.category}`));
    const sign = t.kind === "expense" ? "-" : "+";
    row.append(grow, el("div", `amount-${t.kind}`, sign + fmt(t.amount)));
    body.appendChild(row);
  }
}

function renderNotes(body, notes) {
  body.innerHTML = "";
  if (!notes.length) return body.appendChild(el("p", "empty", "မှတ်စု မရှိသေးပါ"));
  for (const n of notes) {
    const row = el("div", "item");
    const grow = el("div", "grow");
    grow.appendChild(el("strong", "", n.title));
    if (n.content) grow.appendChild(el("div", "", n.content));
    grow.appendChild(el("div", "meta", n.created_at.slice(0, 16).replace("T", " ") + (n.tags ? " · #" + n.tags : "")));
    row.appendChild(grow);
    body.appendChild(row);
  }
}

document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => {
    currentTab = tab.dataset.tab;
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
    loadPanel();
  })
);

$("toggle-panel").addEventListener("click", () => {
  $("panel").classList.toggle("open");
  loadPanel();
});
$("close-panel").addEventListener("click", () => $("panel").classList.remove("open"));
$("toggle-sidebar").addEventListener("click", () => $("sidebar").classList.toggle("open"));

// ---------- Status / Google ----------

async function loadStatus() {
  const s = await fetch("/api/status").then((r) => r.json());
  $("model").textContent = s.model;
  const btn = $("google-btn");
  if (s.google_connected) {
    btn.textContent = "✓ Google ချိတ်ပြီး";
    btn.classList.add("connected");
    btn.onclick = async () => {
      if (!confirm("Google account ကို ဖြုတ်မလား?")) return;
      await fetch("/auth/google/disconnect", { method: "POST" });
      loadStatus();
    };
  } else {
    btn.textContent = "Google ချိတ်ရန်";
    btn.classList.remove("connected");
    btn.onclick = () => {
      if (!s.google_configured) {
        alert("google_client_secret.json မရှိသေးပါ။ README ထဲက 'Gmail / Calendar ချိတ်နည်း' ကို ကြည့်ပါ။");
        return;
      }
      location.href = "/auth/google";
    };
  }
  if (!s.api_key_set) {
    addMessage("error", "⚠️ OPENROUTER_API_KEY မထည့်ရသေးပါ။ assistant/.env ဖိုင်ထဲမှာ ထည့်ပြီး server ကို ပြန်စပါ။");
  }
}

// ---------- Start ----------
if (location.search.includes("google=connected")) history.replaceState(null, "", "/");
loadStatus();
loadConversations();
loadPanel();
input.focus();

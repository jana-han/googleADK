// Corner Café front end. No framework: it reads the server's event stream and
// updates three views (chat, order, trace) from it.

const $ = (sel) => document.querySelector(sel);
const els = {
  messages: $("#messages"),
  input: $("#input"),
  send: $("#send"),
  composer: $("#composer"),
  prompts: $("#prompts"),
  status: $("#status"),
  badge: $("#mode-badge"),
  trace: $("#trace"),
  stateJson: $("#state-json"),
  showState: $("#show-state"),
  agentMap: $("#agent-map"),
  cart: $("#cart"),
  total: $("#cart-total"),
  placed: $("#placed-banner"),
  suggested: $("#suggested"),
  guestName: $("#guest-name"),
  guestTaste: $("#guest-taste"),
  orderStatus: $("#order-status"),
  menu: $("#menu"),
  guestSelect: $("#guest-select"),
  timeSelect: $("#time-select"),
  weatherSelect: $("#weather-select"),
  contextNow: $("#context-now"),
  habits: $("#habits"),
  usuals: $("#usuals"),
  pastOrders: $("#past-orders"),
};

const AGENT_LABEL = {
  cafe_host: "Host",
  menu_agent: "Menu",
  recommender_agent: "Recommender",
  checkout_agent: "Checkout",
};

let sessionId = null;
let busy = false;
let currency = "$";
let lastCart = {};
let callCounts = {};
let turnCount = 0;
let currentContext = null;
let lastPlacedId = "";

// ---------------------------------------------------------------- who, when, weather

function guestId() {
  const chosen = els.guestSelect.value;
  if (chosen && chosen !== "self") return chosen;
  let id = localStorage.getItem("cafe_guest_id");
  if (!id) {
    id = "guest-" + Math.random().toString(36).slice(2, 10);
    localStorage.setItem("cafe_guest_id", id);
  }
  return id;
}

function contextChoice() {
  return {
    time: els.timeSelect.value || null,
    weather: els.weatherSelect.value || null,
    tz: Intl.DateTimeFormat().resolvedOptions().timeZone || null,
  };
}

const PERIOD_LABEL = { morning: "Breakfast", lunch: "Lunch", afternoon: "Afternoon", evening: "Evening" };

function renderContext(ctx) {
  if (!ctx) return;
  currentContext = ctx;
  const w = ctx.weather || {};
  const weather = w.summary
    ? `<span class="ctx-pill ${w.feel === "cold" || w.wet ? "cold" : w.feel === "hot" ? "hot" : ""}" title="${w.source === "live" ? "Live weather at the café" : "Simulated weather"}">${escapeHtml(w.summary)}</span>`
    : `<span class="ctx-pill" title="Live weather could not be loaded">Weather unavailable</span>`;
  els.contextNow.innerHTML =
    `<span class="ctx-pill"><strong>${escapeHtml(ctx.weekday)} ${escapeHtml(ctx.time)}</strong></span>` +
    `<span class="ctx-pill">${escapeHtml(PERIOD_LABEL[ctx.period] || ctx.period)}</span>` + weather;
}

async function previewContext() {
  const q = new URLSearchParams(Object.entries(contextChoice()).filter(([, v]) => v));
  renderContext(await (await fetch(`/api/context?${q}`)).json());
  if (currentContext) loadHistory();
}

const itemsText = (items) => Object.entries(items).map(([i, q]) => `${q} × ${i}`).join(", ");

async function loadHistory() {
  const period = currentContext ? currentContext.period : "";
  const res = await fetch(`/api/history?user_id=${encodeURIComponent(guestId())}&period=${period}`);
  if (!res.ok) return;
  const { orders, insights } = await res.json();
  const usual = insights.usual;
  const last = insights.last_order;
  const placed = els.orderStatus.textContent === "placed";
  const bits = [];
  if (!insights.visits) {
    bits.push(`<div class="new">New guest: no history yet. Place an order and it will be remembered for next time.</div>`);
  }
  if (usual) {
    bits.push(`<div class="habit"><span class="what"><span class="label">Usual ${escapeHtml(PERIOD_LABEL[usual.period] || usual.period)} order · ${usual.times} of last ${usual.out_of}</span>${escapeHtml(itemsText(usual.items))} · ${money(usual.total)}</span>
      ${placed ? "" : `<button class="habit-btn" data-say="My usual, please">Order my usual</button>`}</div>`);
  } else if (insights.visits) {
    bits.push(`<div class="new">No usual ${escapeHtml((PERIOD_LABEL[period] || period).toLowerCase())} order yet.</div>`);
  }
  if (last) {
    bits.push(`<div class="habit"><span class="what"><span class="label">Last order · ${escapeHtml(last.weekday)} ${escapeHtml(last.period)}</span>${escapeHtml(itemsText(last.items))} · ${money(last.total)}</span>
      ${placed ? "" : `<button class="habit-btn" data-say="Same as last time">Same again</button>`}</div>`);
  }
  els.habits.innerHTML = bits.join("");

  els.usuals.innerHTML = Object.entries(insights.usual_by_period)
    .map(([p, u]) => `<li class="${p === period ? "now" : ""}"><span class="period">${escapeHtml(PERIOD_LABEL[p])}</span>${u ? `${escapeHtml(itemsText(u.items))} <span class="muted">· ${u.times} of ${u.out_of}</span>` : `<span class="muted">not yet</span>`}</li>`)
    .join("");
  els.pastOrders.innerHTML = orders.length
    ? orders
        .map((o) => `<li><div class="when"><span>${escapeHtml(o.weekday)} ${escapeHtml(o.placed_at.slice(5, 10))} · ${escapeHtml(o.placed_at.slice(11))} · ${escapeHtml(o.period)}</span><span>${escapeHtml(o.weather || "")}</span></div>
          <div class="items">${escapeHtml(itemsText(o.items))} · ${money(o.total)}</div></li>`)
        .join("")
    : `<li class="empty">No past orders yet.</li>`;
}

// ---------------------------------------------------------------- helpers

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Just enough Markdown for agent replies: paragraphs, bullet lists, **bold**, *italic*, `code`.
function renderMarkdown(text) {
  const inline = (s) =>
    escapeHtml(s)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*(?!\s)(.+?)\*(?!\*)/g, "$1<em>$2</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  const out = [];
  let list = null;
  for (const raw of String(text).split("\n")) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (bullet) {
      if (!list) { list = []; }
      list.push(`<li>${inline(bullet[1])}</li>`);
      continue;
    }
    if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
    if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  if (list) out.push(`<ul>${list.join("")}</ul>`);
  return out.join("");
}

const money = (n) => `${currency}${Number(n || 0).toFixed(2)}`;

function compactArgs(args) {
  const entries = Object.entries(args || {});
  if (!entries.length) return "()";
  return "(" + entries.map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(", ") + ")";
}

function resultSummary(name, r) {
  const status = r.status || "ok";
  const good = ["success", "saved", "added", "removed", "ok", "ready", "placed"].includes(status);
  let extra = "";
  if (name === "add_item" || name === "remove_item") {
    if (r.cart_total !== undefined) extra = ` · total ${money(r.cart_total)}`;
  } else if (name === "recommend") {
    extra = ` · ${(r.suggestions || []).map((s) => s.item).join(", ") || "none"}`;
  } else if (name === "show_menu") {
    const n = Object.values(r.menu || {}).reduce((a, items) => a + items.length, 0);
    extra = ` · ${n} items`;
  } else if (name === "place_order" && r.order_id) {
    extra = ` · ${r.order_id}`;
  } else if (name === "review_order" && r.total !== undefined) {
    extra = ` · ${money(r.total)}`;
  }
  return `<span class="${good ? "ok-status" : "bad-status"}">${escapeHtml(status)}</span>${escapeHtml(extra)}`;
}

function scrollToEnd(el) { el.scrollTop = el.scrollHeight; }

// ---------------------------------------------------------------- chat

function addMessage(kind, text, agent) {
  const div = document.createElement("div");
  div.className = `msg ${kind}`;
  if (agent) div.dataset.agent = agent;
  const who = kind === "guest" ? "You" : kind === "error" ? "Error" : `${AGENT_LABEL[agent] || agent} · <span class="mono">${escapeHtml(agent)}</span>`;
  div.innerHTML = `<div class="who">${who}</div><div class="bubble">${kind === "guest" ? escapeHtml(text) : renderMarkdown(text)}</div>`;
  els.messages.appendChild(div);
  scrollToEnd(els.messages);
}

function welcome() {
  els.messages.innerHTML = `<div class="welcome">
    <strong>Welcome to Corner Café.</strong> Say “Hi!” to be greeted with the weather and your usual order, or tap a suggestion below.
    Switch the guest, time and weather above to see the agents adapt.
    Four agents share this conversation: the <strong>host</strong> greets you and routes, the <strong>menu</strong> agent manages your order,
    the <strong>recommender</strong> suggests pairings, and <strong>checkout</strong> confirms and places it.
    The trace on the right shows every handoff and tool call as it happens.</div>`;
}

function setBusy(on, agent) {
  busy = on;
  els.send.disabled = on;
  els.input.disabled = on;
  els.prompts.querySelectorAll("button").forEach((b) => (b.disabled = on));
  if (on) {
    const a = agent || "cafe_host";
    els.status.innerHTML = `<span class="dot" style="background: var(--${cssAgent(a)})"></span>${escapeHtml(AGENT_LABEL[a] || a)} is working…`;
  } else {
    els.status.textContent = "";
    els.input.focus();
  }
}

function cssAgent(a) {
  return { cafe_host: "host", menu_agent: "menu", recommender_agent: "recommender", checkout_agent: "checkout" }[a] || "accent";
}

// ---------------------------------------------------------------- agent map

function renderAgentMap(tree) {
  const node = (a, root) => `
    <div class="agent-node ${root ? "root" : ""}" data-agent="${a.name}" id="node-${a.name}">
      <span class="calls" id="calls-${a.name}"></span>
      <div class="name">${escapeHtml(a.name).replace(/_/g, "_<wbr>")}</div>
      <div class="tools">${a.tools.length ? a.tools.map((t) => escapeHtml(t).replace(/_/g, "_<wbr>")).join(" · ") : "no tools"}</div>
    </div>`;
  els.agentMap.innerHTML =
    node(tree, true) +
    `<div class="agent-links" aria-hidden="true"><svg viewBox="0 0 300 14" preserveAspectRatio="none">
       <path d="M150 0 V6 M50 6 H250 M50 6 V14 M150 6 V14 M250 6 V14" stroke="#d8c9b4" stroke-width="1.5" fill="none" vector-effect="non-scaling-stroke"/></svg></div>` +
    tree.sub_agents.map((a) => node(a, false)).join("");
}

function setActiveAgent(name) {
  document.querySelectorAll(".agent-node").forEach((n) => n.classList.toggle("active", n.dataset.agent === name));
}

function bumpCalls(agent) {
  callCounts[agent] = (callCounts[agent] || 0) + 1;
  const badge = document.getElementById(`calls-${agent}`);
  if (badge) {
    badge.textContent = callCounts[agent];
    badge.classList.add("show");
    badge.title = `${callCounts[agent]} tool call(s) this session`;
  }
}

// ---------------------------------------------------------------- order panel

function renderState(state) {
  if (!state) return;
  els.guestName.textContent = state.name || "–";
  els.guestTaste.textContent = state.taste || "–";
  const status = state.order_status || "open";
  els.orderStatus.textContent = status;
  els.orderStatus.className = `pill ${status}`;

  const cart = state.cart || {};
  const items = Object.entries(cart);
  if (!items.length) {
    els.cart.innerHTML = `<li class="empty">Nothing yet. Try “add a flat white”.</li>`;
  } else {
    els.cart.innerHTML = items
      .map(([item, qty]) => {
        const changed = lastCart[item] !== qty;
        const price = (menuPrices[item] || 0) * qty;
        const locked = status === "placed";
        return `<li class="${changed ? "flash" : ""}">
          <span class="qty">${qty}×</span><span class="item">${escapeHtml(item)}</span>
          <span class="price">${money(price)}</span>
          ${locked ? "" : `<button class="icon-btn" title="Ask the agent to remove one" data-say="Remove one ${escapeHtml(item)}">−</button>
          <button class="icon-btn" title="Ask the agent to add one more" data-say="Add one ${escapeHtml(item)}">+</button>`}
        </li>`;
      })
      .join("");
  }
  lastCart = { ...cart };
  els.total.textContent = money(state.cart_total);

  if (status === "placed" && state.order_id) {
    els.placed.hidden = false;
    els.placed.textContent = `Order ${state.order_id} placed. Start a new session to order again.`;
  } else {
    els.placed.hidden = true;
  }

  const suggested = (state.suggested || []).filter((s) => !cart[s]);
  els.suggested.innerHTML = suggested.length
    ? suggested
        .map((s) => `<li><span class="item">${escapeHtml(s)}<span class="reason">${escapeHtml(reasons[s] || "")}</span></span>
            <span class="price">${money(menuPrices[s])}</span>
            ${status === "placed" ? "" : `<button class="add-btn" data-say="Add the ${escapeHtml(s)}">Add</button>`}</li>`)
        .join("")
    : `<li class="empty">Ask “what goes with it?”</li>`;

  els.stateJson.textContent = JSON.stringify(state, null, 2);
}

const menuPrices = {};
const reasons = {};

async function loadMenu() {
  const res = await fetch("/api/menu");
  const data = await res.json();
  currency = data.currency;
  els.menu.innerHTML = Object.entries(data.categories)
    .map(([cat, items]) => {
      items.forEach((i) => (menuPrices[i.item] = i.price));
      return `<div class="menu-cat card"><h3>${escapeHtml(cat)}</h3>${items
        .map((i) => `<div class="menu-item">
            <span class="name">${escapeHtml(i.item)}${i.tags.filter((t) => t === "spicy" || t === "vegetarian").map((t) => `<span class="tag ${t}">${t}</span>`).join("")}</span>
            <span class="price">${money(i.price)}</span>
            <span class="desc">${escapeHtml(i.description)}</span>
            <span class="acts">
              <button class="small-btn" data-say="Tell me about the ${escapeHtml(i.item)}">Ask</button>
              <button class="small-btn" data-say="Add a ${escapeHtml(i.item)}">Add</button>
            </span>
          </div>`)
        .join("")}</div>`;
    })
    .join("");
}

// ---------------------------------------------------------------- trace

function traceItem(cls, html, agent) {
  const empty = els.trace.querySelector(".trace-empty");
  if (empty) empty.remove();
  const li = document.createElement("li");
  li.className = `tr ${cls}`;
  if (agent) li.dataset.agent = agent;
  li.innerHTML = html;
  els.trace.appendChild(li);
  scrollToEnd(els.trace);
  return li;
}

function traceTurn(message) {
  const empty = els.trace.querySelector(".trace-empty");
  if (empty) empty.remove();
  turnCount += 1;
  const li = document.createElement("li");
  li.className = "trace-turn";
  li.innerHTML = `<span class="q">${turnCount}. “${escapeHtml(message)}”</span><span class="ms"></span>`;
  els.trace.appendChild(li);
  scrollToEnd(els.trace);
  return li;
}

// ---------------------------------------------------------------- talking to the server

async function newSession() {
  const res = await fetch("/api/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: guestId(), ...contextChoice() }),
  });
  const data = await res.json();
  sessionId = data.session_id;
  lastCart = {};
  callCounts = {};
  turnCount = 0;
  Object.keys(reasons).forEach((k) => delete reasons[k]);
  document.querySelectorAll(".calls").forEach((b) => b.classList.remove("show"));
  els.trace.innerHTML = `<li class="trace-empty">Every handoff, tool call and state change shows up here as it happens.</li>`;
  welcome();
  renderState(data.state);
  renderContext(data.state.context);
  setActiveAgent("cafe_host");
  loadHistory();
}

function handle(evt, turnLi) {
  switch (evt.type) {
    case "transfer":
      setActiveAgent(evt.to);
      setBusy(true, evt.to);
      traceItem("transfer", `<span class="agent" data-agent="${evt.from}">${escapeHtml(evt.from)}</span><span class="arrow">→</span><span class="agent" data-agent="${evt.to}">${escapeHtml(evt.to)}</span> <span class="muted">handoff</span>`, evt.to);
      break;
    case "tool_call":
      setActiveAgent(evt.agent);
      setBusy(true, evt.agent);
      bumpCalls(evt.agent);
      traceItem("call", `<span class="agent">${escapeHtml(evt.agent)}</span> <span class="fn">${escapeHtml(evt.name)}</span><span class="args">${escapeHtml(compactArgs(evt.args))}</span>`, evt.agent);
      break;
    case "tool_result":
      if (evt.name === "recommend") {
        (evt.response.suggestions || []).forEach((s) => (reasons[s.item] = s.reason));
      }
      traceItem("result", `<details><summary>↳ ${resultSummary(evt.name, evt.response)}</summary><pre>${escapeHtml(JSON.stringify(evt.response, null, 2))}</pre></details>`, evt.agent);
      break;
    case "state":
      traceItem("state", `state ← ${evt.changed.map((k) => `<span class="chip">${escapeHtml(k)}</span>`).join("")}`);
      renderState(evt.state);
      break;
    case "message":
      setActiveAgent(evt.agent);
      addMessage("agent", evt.text, evt.agent);
      traceItem("message", `<span class="agent">${escapeHtml(evt.agent)}</span> replied to the guest`, evt.agent);
      break;
    case "error":
      addMessage("error", evt.message);
      traceItem("error", escapeHtml(evt.message));
      break;
    case "turn_start":
      renderContext(evt.context);
      break;
    case "done":
      if (turnLi) turnLi.querySelector(".ms").textContent = `${evt.ms} ms`;
      renderState(evt.state);
      loadHistory();
      break;
  }
}

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  if (!sessionId) await newSession();
  addMessage("guest", text);
  els.input.value = "";
  setBusy(true);
  const turnLi = traceTurn(text);
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, user_id: guestId(), message: text, ...contextChoice() }),
    });
    if (!res.ok || !res.body) throw new Error(`Server replied ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const chunk = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const line = chunk.split("\n").find((l) => l.startsWith("data: "));
        if (line) handle(JSON.parse(line.slice(6)), turnLi);
      }
    }
  } catch (err) {
    addMessage("error", String(err.message || err));
  } finally {
    setBusy(false);
  }
}

// ---------------------------------------------------------------- wiring

els.composer.addEventListener("submit", (e) => {
  e.preventDefault();
  send(els.input.value);
});

document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-prompt],[data-say]");
  if (t) send(t.dataset.prompt || t.dataset.say);
  const tab = e.target.closest(".tab");
  if (tab) {
    document.querySelectorAll(".tab").forEach((b) => {
      const on = b === tab;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on);
      document.getElementById(b.dataset.tab).hidden = !on;
    });
  }
});

$("#new-session").addEventListener("click", () => !busy && newSession());
els.guestSelect.addEventListener("change", () => !busy && newSession());
els.timeSelect.addEventListener("change", previewContext);
els.weatherSelect.addEventListener("change", previewContext);
els.showState.addEventListener("change", () => (els.stateJson.hidden = !els.showState.checked));

(async function init() {
  welcome();
  try {
    const info = await (await fetch("/api/info")).json();
    els.badge.textContent = info.mode === "gemini" ? `Gemini · ${info.model}` : "Offline demo model";
    els.badge.className = `badge ${info.mode}`;
    els.badge.title = info.mode === "gemini"
      ? "Agents are running on Gemini."
      : "No Gemini key set, so a rule-based stand-in model drives the agents. Everything else is real ADK.";
    renderAgentMap(info.agents);
    const guests = await (await fetch("/api/guests")).json();
    els.guestSelect.innerHTML =
      guests.guests.map((g) => `<option value="${escapeHtml(g.user_id)}" title="${escapeHtml(g.about)}">${escapeHtml(g.name)} · regular</option>`).join("") +
      `<option value="self">You · new guest</option>`;
    els.weatherSelect.innerHTML += Object.entries(guests.weather_presets)
      .map(([k, label]) => `<option value="${escapeHtml(k)}">${escapeHtml(label)}</option>`).join("");
    await loadMenu();
    await newSession();
  } catch (err) {
    addMessage("error", `Could not reach the server: ${err.message || err}`);
  }
})();

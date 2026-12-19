// Corner Café front end. No framework: it reads the server's event stream and
// turns it into a chat with food cards, a live order, and the agent trace.
//
// The journey: the guest scans their table's QR code (/?table=4), the waiter
// greets them and asks how they feel, suggests food for that mood and their
// history, offers an upgrade when they order, confirms, and sends the order
// to the kitchen. The tracker then follows the order until it is ready.

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const els = {
  messages: $("#messages"),
  typing: $("#typing"),
  typingText: $("#typing-text"),
  trace: $("#trace"),
  stateJson: $("#state-json"),
  showState: $("#show-state"),
  agentMap: $("#agent-map"),
  agentsPanel: $("#agents-panel"),
  agentsSlot: $("#agents-slot"),
  asideSlot: $("#aside-agents-slot"),
  aside: $(".aside"),
  menuGrid: $("#menu-grid"),
  menuFilters: $("#menu-filters"),
  guestOptions: $("#guest-options"),
  timeSeg: $("#time-seg"),
  weatherSeg: $("#weather-seg"),
  contextNow: $("#context-now"),
  contextText: $("#context-text"),
  greeting: $("#home-greeting"),
  usualCard: $("#usual-card"),
  usuals: $("#usuals"),
  pastOrders: $("#past-orders"),
  cartSheet: $("#cart-sheet"),
  voice: $("#voice"),
  voiceTranscript: $("#voice-transcript"),
  voiceReply: $("#voice-reply"),
  voiceStatus: $("#voice-status"),
  micBtn: $("#mic-btn"),
  speakToggle: $("#speak-toggle"),
  replies: $("#replies"),
  moodChips: $("#mood-chips"),
  tableBadge: $("#table-badge"),
};

const AGENT_LABEL = {
  cafe_host: "Concierge",
  menu_agent: "Menu agent",
  recommender_agent: "Recommender",
  checkout_agent: "Checkout",
};
const AGENT_ICON = { cafe_host: "i-sparkle", menu_agent: "i-list", recommender_agent: "i-sparkles", checkout_agent: "i-cart" };
const PERIOD_LABEL = { morning: "Breakfast", lunch: "Lunch", afternoon: "Afternoon", evening: "Evening" };
const PERIOD_WORD = { morning: "breakfast", lunch: "lunch", afternoon: "afternoon", evening: "evening" };

// Each menu item gets an emoji on a soft gradient for its category. Add an
// "image" field to an item in cafe_agent/menu.py and the photo is used instead.
const EMOJI = {
  "Butter Croissant": "🥐", "Avocado Toast": "🥑", "Bacon & Egg Roll": "🥓",
  "Spicy Chicken Burger": "🍔", "Classic Beef Burger": "🍔", "Jalapeño Halloumi Wrap": "🌯",
  "Veggie Wrap": "🌯", "Margherita Flatbread": "🍕", "Tomato Basil Soup": "🍅",
  "Fries": "🍟", "Peri-Peri Fries": "🍟", "Side Salad": "🥗",
  "Cola": "🥤", "Iced Tea": "🍹", "Mango Lassi": "🥭", "Flat White": "☕", "Cappuccino": "☕",
  "Hot Chocolate": "🍫", "Iced Latte": "🧋", "Fresh Lemonade": "🍋",
  "Chocolate Brownie": "🍫", "Lemon Cheesecake": "🍰",
};
const CATEGORY_EMOJI = { breakfast: "🥐", mains: "🍽️", sides: "🍟", drinks: "🥤", desserts: "🍰" };
const WEATHER_EMOJI = { clear: "☀️", cloudy: "⛅", rain: "🌧️", snow: "❄️", fog: "🌫️", storm: "⛈️" };
const PRESET_EMOJI = { hot: "☀️", mild: "⛅", rainy: "🌧️", cold: "❄️" };
// What a guest says when they tap a mood
const MOOD_SAY = {
  light: "Something light, please",
  hungry: "I'm feeling really hungry",
  comfort: "I'm in the mood for comfort food",
  treat: "I fancy a treat",
  spicy: "I'm in the mood for something spicy",
  healthy: "Something healthy, please",
  energy: "I need a pick-me-up",
};
const KITCHEN_STEPS = [
  ["received", "🧾", "Received"],
  ["preparing", "👩‍🍳", "Preparing"],
  ["ready", "🛎️", "Ready"],
];

// The table comes from the QR code: /?table=4. It is kept for this tab.
const urlTable = new URLSearchParams(location.search).get("table");
if (urlTable) sessionStorage.setItem("cafe_table", urlTable);
const table = (sessionStorage.getItem("cafe_table") || "").replace(/[^A-Za-z0-9-]/g, "").slice(0, 8);

const WIDE = window.matchMedia("(min-width: 1200px)");
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

let sessionId = null;
let busy = false;
let currency = "$";
const menu = {}; // item name -> {price, category, tags, description, image?}
let lastState = {};
let lastCart = {};
let callCounts = {};
let turnCount = 0;
let currentContext = null;
let guests = [];
let pendingCards = [];
let menuFilter = "all";
let moods = {};
let turnResults = [];
const trackers = {}; // order id -> interval
const choice = { guest: "demo-priya", time: "", weather: "" };

// ---------------------------------------------------------------- helpers

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const money = (n) => `${currency}${Number(n || 0).toFixed(2)}`;
const icon = (id) => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const itemsText = (items) => Object.entries(items).map(([i, q]) => (q > 1 ? `${q} × ${i}` : i)).join(" + ");

// An order line is a menu item, or an upgraded one: "Flat White (Large)".
function splitLine(key) {
  const m = String(key).match(/^(.+) \(([^()]+)\)$/);
  return m && menu[m[1]] ? [m[1], m[2]] : [key, ""];
}

function linePrice(key) {
  const [item, upgrade] = splitLine(key);
  const info = menu[item] || {};
  const extra = (info.upgrades || []).find((u) => u.name === upgrade);
  return (info.price || 0) + (extra ? extra.price : 0);
}

function lineLabel(key) {
  const [item, upgrade] = splitLine(key);
  return `${escapeHtml(item)}${upgrade ? ` <span class="up-tag">${escapeHtml(upgrade)}</span>` : ""}`;
}

function art(key, cls = "") {
  const item = splitLine(key)[0];
  const info = menu[item] || {};
  const inner = info.image ? `<img src="${escapeHtml(info.image)}" alt="">` : EMOJI[item] || CATEGORY_EMOJI[info.category] || "🍽️";
  return `<span class="art ${escapeHtml(info.category || "")} ${cls}" aria-hidden="true">${inner}</span>`;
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
      (list ||= []).push(`<li>${inline(bullet[1])}</li>`);
      continue;
    }
    if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
    if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  if (list) out.push(`<ul>${list.join("")}</ul>`);
  return out.join("");
}

// Drop bullet lines that only repeat items already shown as cards.
function withoutCardedLines(text, items) {
  if (!items.length) return text;
  const names = items.map((i) => i.toLowerCase());
  return String(text)
    .split("\n")
    .filter((line) => {
      if (!/^\s*(?:[-*•]|\d+[.)])\s+/.test(line)) return true;
      const l = line.toLowerCase();
      return !names.some((n) => l.includes(n));
    })
    .join("\n")
    .trim();
}

const plainText = (text) =>
  String(text).replace(/\*\*|`/g, "").replace(/(^|\s)\*(\S)/g, "$1$2").replace(/^\s*(?:[-*•]|\d+[.)])\s+/gm, "").replace(/\n+/g, ". ").replace(/\.\s*\./g, ".");

function compactArgs(args) {
  const entries = Object.entries(args || {});
  if (!entries.length) return "()";
  return "(" + entries.map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(", ") + ")";
}

function resultSummary(name, r) {
  const status = r.status || "ok";
  const good = ["success", "saved", "added", "removed", "ok", "ready", "placed"].includes(status);
  let extra = "";
  if (["add_item", "remove_item", "order_usual", "reorder_last"].includes(name)) {
    if (r.cart_total !== undefined) extra = ` · total ${money(r.cart_total)}`;
  } else if (name === "recommend") {
    extra = ` · ${(r.suggestions || []).map((s) => s.item).join(", ") || "none"}`;
  } else if (name === "show_menu") {
    extra = ` · ${Object.values(r.menu || {}).reduce((a, items) => a + items.length, 0)} items`;
  } else if (name === "place_order" && r.order_id) {
    extra = ` · ${r.order_id}`;
  } else if (name === "review_order" && r.total !== undefined) {
    extra = ` · ${money(r.total)}`;
  } else if (name === "get_guest_context") {
    extra = ` · ${r.period}, ${r.weather || "no weather"}${r.usual_now ? ", has a usual" : ""}`;
  }
  return `<span class="${good ? "ok-status" : "bad-status"}">${escapeHtml(status)}</span>${escapeHtml(extra)}`;
}

const scrollToEnd = (el) => (el.scrollTop = el.scrollHeight);

// ---------------------------------------------------------------- views

const VIEWS = ["home", "menu", "chat", "you", "agents"];

function showView(name) {
  if (!VIEWS.includes(name)) name = "home";
  if (name === "agents" && WIDE.matches) {
    // On wide screens the agents are always visible in the side column.
    els.aside.classList.remove("glow");
    void els.aside.offsetWidth;
    els.aside.classList.add("glow");
    return;
  }
  $$(".view").forEach((v) => v.classList.toggle("active", v.dataset.panel === name));
  $$(".nav-btn").forEach((b) => {
    const on = b.dataset.view === name;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  if (location.hash.slice(1) !== name) history.replaceState(null, "", `#${name}`);
  if (name === "chat") scrollToEnd(els.messages);
}

const currentView = () => ($(".view.active") || {}).dataset?.panel || "home";

function placeAgentsPanel() {
  const target = WIDE.matches ? els.asideSlot : els.agentsSlot;
  if (els.agentsPanel.parentElement !== target) target.appendChild(els.agentsPanel);
  if (WIDE.matches && currentView() === "agents") showView("chat");
}

function openSheet() { els.cartSheet.hidden = false; }
function closeSheet() { els.cartSheet.hidden = true; }

// ---------------------------------------------------------------- who, when, weather

function guestId() {
  if (choice.guest && choice.guest !== "self") return choice.guest;
  let id = localStorage.getItem("cafe_guest_id");
  if (!id) {
    id = "guest-" + Math.random().toString(36).slice(2, 10);
    localStorage.setItem("cafe_guest_id", id);
  }
  return id;
}

function contextChoice() {
  return {
    time: choice.time || null,
    weather: choice.weather || null,
    tz: Intl.DateTimeFormat().resolvedOptions().timeZone || null,
  };
}

function weatherEmoji(ctx) {
  const w = (ctx && ctx.weather) || {};
  if (w.condition === "clear" && ctx.period === "evening") return "🌙";
  return WEATHER_EMOJI[w.condition] || "🌤️";
}

function renderContext(ctx) {
  if (!ctx) return;
  currentContext = ctx;
  const w = ctx.weather || {};
  const cls = w.feel === "cold" || w.wet ? "cold" : w.feel === "hot" ? "hot" : "";
  els.contextNow.innerHTML =
    `<span class="ctx-pill"><strong>${escapeHtml(ctx.weekday)} ${escapeHtml(ctx.time)}</strong></span>` +
    `<span class="ctx-pill">${escapeHtml(PERIOD_LABEL[ctx.period] || ctx.period)}</span>` +
    (w.summary
      ? `<span class="ctx-pill ${cls}" title="${w.source === "live" ? "Live weather at the café" : "Simulated weather"}">${weatherEmoji(ctx)} ${escapeHtml(w.summary)}</span>`
      : `<span class="ctx-pill" title="Live weather could not be loaded">Weather unavailable</span>`);
  els.contextText.textContent = `${weatherEmoji(ctx)}  ${ctx.weekday} ${ctx.time} · ${w.summary || "weather unavailable"}`;
  renderGreeting();
}

function renderGreeting() {
  const name = lastState.name;
  const hello = currentContext ? currentContext.greeting : "Welcome";
  els.greeting.textContent = name ? `${hello}, ${name}` : hello;
}

async function previewContext() {
  const q = new URLSearchParams(Object.entries(contextChoice()).filter(([, v]) => v));
  renderContext(await (await fetch(`/api/context?${q}`)).json());
  loadHistory();
}

function setSeg(seg, attr, value) {
  $$("button", seg).forEach((b) => b.setAttribute("aria-checked", String(b.dataset[attr] === value)));
}

function renderGuests() {
  const opts = [
    ...guests.map((g) => ({ id: g.user_id, name: g.name, about: g.about })),
    { id: "self", name: "You", about: "A new guest. Tell the concierge your name and it will remember you." },
  ];
  els.guestOptions.innerHTML = opts
    .map((g) => `<button type="button" class="guest-opt" role="radio" data-guest="${escapeHtml(g.id)}" aria-checked="${g.id === choice.guest}">
        <span class="av" aria-hidden="true">${escapeHtml(g.name[0])}</span>
        <span><span class="nm">${escapeHtml(g.name)}${g.id === "self" ? "" : ` <span class="tag-soft">regular</span>`}</span><span class="ab">${escapeHtml(g.about)}</span></span>
      </button>`)
    .join("");
}

async function loadHistory() {
  const period = currentContext ? currentContext.period : "";
  const res = await fetch(`/api/history?user_id=${encodeURIComponent(guestId())}&period=${period}`);
  if (!res.ok) return;
  const { orders, insights } = await res.json();
  const usual = insights.usual;
  const placed = lastState.order_status === "placed";

  // Home: the usual order for right now, or a hint for a new guest
  if (usual && !placed) {
    const first = Object.keys(usual.items)[0];
    els.usualCard.innerHTML = `${art(first)}
      <div class="what"><div class="label">Your usual ${escapeHtml(PERIOD_WORD[usual.period] || usual.period)}</div>
        <div class="items">${escapeHtml(itemsText(usual.items))}</div>
        <div class="sub">${money(usual.total)} · ${usual.times} of your last ${usual.out_of} ${escapeHtml(PERIOD_WORD[usual.period] || "")} orders</div></div>
      <button class="btn btn-amber" data-say="My usual, please">Order it</button>`;
    els.usualCard.hidden = false;
  } else if (!insights.visits) {
    els.usualCard.innerHTML = `<span class="art" aria-hidden="true">👋</span>
      <div class="what"><div class="label">First visit</div><div class="items">Say hi and tell me your name.</div>
        <div class="sub">I’ll remember what you order and suggest it next time.</div></div>
      <button class="btn btn-amber" data-say="Hi!">Say hi</button>`;
    els.usualCard.hidden = false;
  } else {
    els.usualCard.hidden = true;
  }

  els.usuals.innerHTML = Object.entries(insights.usual_by_period)
    .map(([p, u]) => `<li class="${p === period ? "now" : ""}"><span class="period">${escapeHtml(PERIOD_LABEL[p])}</span>
        <span>${u ? `${escapeHtml(itemsText(u.items))} <span class="muted">· ${u.times} of ${u.out_of}</span>` : `<span class="muted">not yet</span>`}</span></li>`)
    .join("");
  els.pastOrders.innerHTML = orders.length
    ? orders
        .map((o) => `<li><div class="when"><span>${escapeHtml(o.weekday)} ${escapeHtml(o.placed_at.slice(5, 10))} · ${escapeHtml(o.placed_at.slice(11))} · ${escapeHtml(o.period)}</span><span>${escapeHtml(o.weather || "")}</span></div>
          <div class="items">${escapeHtml(itemsText(o.items))} · ${money(o.total)}</div></li>`)
        .join("")
    : `<li class="empty">No past orders yet.</li>`;
}

// ---------------------------------------------------------------- the order

function cartHtml(state) {
  const cart = state.cart || {};
  const status = state.order_status || "open";
  const locked = status === "placed";
  const items = Object.entries(cart);
  if (!items.length && !locked) {
    return `<p class="empty">Nothing yet. Ask for something, or try “my usual”.</p>`;
  }
  const lines = items
    .map(([item, qty]) => `<li class="${lastCart[item] !== qty ? "flash" : ""}">
        ${art(item)}
        <span class="nm">${lineLabel(item)}<small>${money(linePrice(item))} each</small></span>
        ${locked
          ? `<span class="qty">×${qty}</span>`
          : `<span class="stepper">
              <button type="button" data-say="Remove one ${escapeHtml(item)}" aria-label="Ask for one less ${escapeHtml(item)}">${icon("i-minus")}</button>
              <span>${qty}</span>
              <button type="button" data-say="Add one ${escapeHtml(item)}" aria-label="Ask for one more ${escapeHtml(item)}">${icon("i-plus")}</button>
            </span>`}
      </li>`)
    .join("");
  const action = locked
    ? trackerHtml(state.order_id)
    : status === "reviewing"
      ? `<div class="cart-actions"><button class="btn btn-amber" data-say="Confirm">${icon("i-check")} Confirm order</button></div>`
      : `<div class="cart-actions"><button class="btn btn-dark" data-say="Checkout">Checkout</button></div>`;
  return `<ul class="cart-lines">${lines}</ul>
    <div class="cart-total-row"><span>Total</span><strong class="cart-total">${money(state.cart_total)}</strong></div>${action}`;
}

function renderState(state) {
  if (!state) return;
  lastState = state;
  const status = state.order_status || "open";
  $$("[data-order-status]").forEach((p) => {
    p.textContent = status;
    p.className = `pill ${status}`;
  });
  const html = cartHtml(state);
  $$("[data-cart]").forEach((c) => (c.innerHTML = html));
  lastCart = { ...(state.cart || {}) };

  const count = Object.values(state.cart || {}).reduce((a, q) => a + q, 0);
  $$(".cart-count").forEach((b) => {
    const was = b.textContent;
    b.textContent = count;
    b.hidden = count === 0;
    if (String(count) !== was && count) {
      b.classList.remove("bump");
      void b.offsetWidth;
      b.classList.add("bump");
    }
  });
  els.stateJson.textContent = JSON.stringify(state, null, 2);
  renderGreeting();
}

// ---------------------------------------------------------------- menu

function foodCard(item, { reason = "", badge = "", add = true, desc = false } = {}) {
  const info = menu[item] || {};
  const tags = (info.tags || []).filter((t) => t === "spicy" || t === "vegetarian");
  const placed = lastState.order_status === "placed";
  return `<div class="food-card">
      <button type="button" class="art ${escapeHtml(info.category || "")}" data-say="Tell me about the ${escapeHtml(item)}" aria-label="Ask about the ${escapeHtml(item)}">${info.image ? `<img src="${escapeHtml(info.image)}" alt="">` : EMOJI[item] || "🍽️"}</button>
      ${badge ? `<span class="badge">${escapeHtml(badge)}</span>` : ""}
      <div class="name">${escapeHtml(item)}</div>
      ${tags.length ? `<div class="tags">${tags.map((t) => `<span class="tag ${t}">${t === "spicy" ? "🌶 spicy" : "🌱 veggie"}</span>`).join("")}</div>` : ""}
      ${reason ? `<div class="reason">${escapeHtml(reason)}</div>` : ""}
      ${desc && info.description ? `<div class="desc">${escapeHtml(info.description)}</div>` : ""}
      ${desc && (info.upgrades || []).length ? `<div class="upg">✨ ${info.upgrades.map((u) => `${escapeHtml(u.name)} +${money(u.price)}`).join(" · ")}</div>` : ""}
      <div class="foot"><span class="price">${money(info.price)}</span>
        ${add && !placed ? `<button type="button" class="add-btn" data-say="Add a ${escapeHtml(item)}" aria-label="Add a ${escapeHtml(item)}">${icon("i-plus")}</button>` : ""}</div>
    </div>`;
}

function renderMenu() {
  const cats = [...new Set(Object.values(menu).map((i) => i.category))];
  els.menuFilters.innerHTML = ["all", ...cats]
    .map((c) => `<button type="button" class="chip ${c === menuFilter ? "active" : ""}" data-filter="${c}" aria-pressed="${c === menuFilter}">${c === "all" ? "All" : `${CATEGORY_EMOJI[c] || ""} ${c[0].toUpperCase() + c.slice(1)}`}</button>`)
    .join("");
  els.menuGrid.innerHTML = Object.entries(menu)
    .filter(([, i]) => menuFilter === "all" || i.category === menuFilter)
    .map(([name]) => foodCard(name, { desc: true }))
    .join("");
}

async function loadMenu() {
  const data = await (await fetch("/api/menu")).json();
  currency = data.currency;
  for (const items of Object.values(data.categories)) {
    for (const i of items) menu[i.item] = i;
  }
  moods = data.moods || {};
  els.moodChips.innerHTML = Object.entries(moods)
    .map(([k, m]) => `<button class="chip" data-say="${escapeHtml(MOOD_SAY[k] || m.label)}"><span class="chip-art">${m.emoji}</span>${escapeHtml(m.label)}</button>`)
    .join("");
  renderMenu();
}

// ---------------------------------------------------------------- chat

function welcome() {
  els.messages.innerHTML = `<div class="welcome">
      <span class="orb" aria-hidden="true"><svg class="orb-spark"><use href="#i-sparkle"/></svg></span>
      <h2>Welcome${table ? ` to table ${escapeHtml(table)}` : ""}!</h2>
      <p>I’m your waiter for today. Say “Hi!” or tell me how you’re feeling, and I’ll suggest something you’ll love: I remember what you usually order.</p>
    </div>`;
}

function addGuest(text) {
  const div = document.createElement("div");
  div.className = "msg guest";
  div.innerHTML = `<div class="msg-body"><div class="bubble">${escapeHtml(text)}</div></div>`;
  els.messages.appendChild(div);
  scrollToEnd(els.messages);
}

function addAgent(agent, text, cards = []) {
  const carded = cards.flatMap((c) => c.items || []);
  const shown = withoutCardedLines(text || "", carded);
  const div = document.createElement("div");
  div.className = "msg agent";
  div.dataset.agent = agent;
  div.innerHTML = `<span class="avatar" aria-hidden="true">${icon(AGENT_ICON[agent] || "i-sparkle")}</span>
    <div class="msg-body">
      <div class="agent-tag">${escapeHtml(AGENT_LABEL[agent] || agent)} <span class="mono">· ${escapeHtml(agent)}</span></div>
      ${shown ? `<div class="bubble">${renderMarkdown(shown)}</div>` : ""}
      ${cards.map((c) => c.html).join("")}
    </div>`;
  els.messages.appendChild(div);
  scrollToEnd(els.messages);
}

function addError(text) {
  const div = document.createElement("div");
  div.className = "msg error";
  div.innerHTML = `<div class="msg-body"><div class="bubble">${escapeHtml(text)}</div></div>`;
  els.messages.appendChild(div);
  scrollToEnd(els.messages);
}

// Turns a tool result into a card for the chat, or nothing.
function cardFor(name, r) {
  const placed = lastState.order_status === "placed";
  switch (name) {
    case "recommend": {
      const s = r.suggestions || [];
      if (!s.length) return null;
      return {
        items: s.map((x) => x.item),
        html: `<div class="food-row">${s.map((x, i) => foodCard(x.item, { reason: x.reason, badge: i === 0 ? "Top pick" : "" })).join("")}</div>`,
      };
    }
    case "show_menu": {
      const items = Object.values(r.menu || {}).flat().map((i) => i.item);
      if (!items.length) return null;
      const shown = items.slice(0, 8);
      return {
        items: shown,
        html: `<div class="food-row">${shown.map((i) => foodCard(i)).join("")}
          ${items.length > shown.length ? `<button type="button" class="food-card see-all" data-view="menu">See all ${items.length}<br>on the menu →</button>` : ""}</div>`,
      };
    }
    case "describe_item":
      if (r.status !== "success") return null;
      return {
        items: [],
        html: `<div class="food-card wide">${art(r.item)}<div class="info">
            <div class="name">${escapeHtml(r.item)}</div>
            <div class="reason">${escapeHtml(r.description)}</div>
            <div class="foot"><span class="price">${money(r.price)}</span>
              ${placed ? "" : `<button type="button" class="add-btn" data-say="Add a ${escapeHtml(r.item)}" aria-label="Add a ${escapeHtml(r.item)}">${icon("i-plus")}</button>`}</div>
          </div></div>`,
      };
    case "add_item":
    case "order_usual":
    case "reorder_last": {
      if (r.status !== "added") return null;
      const items = name === "add_item" ? { [r.item]: r.added } : r.items || {};
      const first = Object.keys(items)[0];
      const note = {
        items: [],
        note: true,
        html: `<div class="added-note">${art(first)} Added ${escapeHtml(itemsText(items))} · total ${money(r.cart_total)}</div>`,
      };
      if (name !== "add_item" || !(r.upgrades || []).length) return note;
      // The waiter's upsell: each upgrade with its price, or no thanks.
      return [note, {
        items: [],
        upsell: true,
        html: `<div class="rich-card upgrade-card">
            <div class="up-head">${art(r.item)}<div><div class="label">Make it even better?</div><h4>${escapeHtml(r.item)}</h4></div></div>
            <div class="up-opts">${r.upgrades
              .map((u) => `<button type="button" class="up-opt" data-say="Upgrade the ${escapeHtml(r.item)}: ${escapeHtml(u.name)}">
                  <span>${escapeHtml(u.pitch[0].toUpperCase() + u.pitch.slice(1))}</span><strong>+${money(u.price)}</strong></button>`)
              .join("")}
              <button type="button" class="up-opt no" data-say="No thanks">No thanks</button></div>
          </div>`,
      }];
    }
    case "upgrade_item":
      if (r.status !== "upgraded") return null;
      return {
        items: [],
        note: true,
        html: `<div class="added-note">${art(r.item)} Upgraded to ${escapeHtml(r.item)} · +${money(r.extra)}</div>`,
      };
    case "review_order":
      if (r.status !== "ready") return null;
      return {
        items: r.lines.map((l) => l.item),
        html: `<div class="rich-card receipt"><h4>Your order</h4><ul class="lines">${r.lines
          .map((l) => `<li>${art(l.item)}<span class="nm">${lineLabel(l.item)} <span class="q">× ${l.quantity}</span></span><span>${money(l.line_total)}</span></li>`)
          .join("")}</ul><div class="sum"><span>Total</span><span>${money(r.total)}</span></div>
          <div class="acts"><button class="btn btn-amber" data-say="Confirm">${icon("i-check")} Confirm</button><button class="btn btn-soft" data-view="menu">Add more</button></div></div>`,
      };
    case "place_order":
      if (r.status !== "placed") return null;
      trackOrder(r.order_id);
      return {
        items: [],
        html: `<div class="rich-card success-card"><div class="tick">${icon("i-check")}</div><h4>Sent to the kitchen</h4>
          <div class="oid">${escapeHtml(r.order_id)} · ${money(r.total)}${r.table ? ` · table ${escapeHtml(r.table)}` : ""}</div>
          <span class="eta">Ready in about ${r.ready_in_minutes} min</span>${trackerHtml(r.order_id)}</div>`,
      };
    case "order_status":
      if (r.status !== "ok") return null;
      trackOrder(r.order_id);
      return { items: [], html: `<div class="rich-card">${trackerHtml(r.order_id)}</div>` };
    case "get_guest_context": {
      const u = r.usual_now;
      if (!u || placed) return null;
      return {
        items: [],
        html: `<div class="rich-card"><h4>Your usual ${escapeHtml(PERIOD_WORD[u.period] || u.period)}</h4><ul class="lines">${Object.entries(u.items)
          .map(([item, q]) => `<li>${art(item)}<span class="nm">${lineLabel(item)} <span class="q">× ${q}</span></span><span>${money(linePrice(item) * q)}</span></li>`)
          .join("")}</ul><div class="sum"><span>${u.times} of your last ${u.out_of}</span><span>${money(u.total)}</span></div>
          <div class="acts"><button class="btn btn-amber" data-say="My usual, please">Order my usual</button></div></div>`,
      };
    }
    case "get_past_orders": {
      const orders = r.orders || [];
      if (!orders.length) return null;
      return {
        items: [],
        html: `<div class="rich-card"><h4>Your past orders</h4><ul class="history-list">${orders
          .map((o) => `<li><div class="when">${escapeHtml(o.day)} · ${escapeHtml(o.period)}${o.weather ? ` · ${escapeHtml(o.weather)}` : ""}</div>${escapeHtml(itemsText(o.items))} · ${money(o.total)}</li>`)
          .join("")}</ul><div class="acts"><button class="btn btn-soft" data-say="Same as last time">Same as last time</button></div></div>`,
      };
    }
    default:
      return null;
  }
}

function takeCards() {
  // Several "added" notes in one turn collapse into one, and the waiter
  // offers one upgrade at a time: the last one.
  const notes = pendingCards.filter((c) => c.note);
  const upsell = pendingCards.filter((c) => c.upsell).slice(-1);
  const cards = notes.slice(-1).concat(pendingCards.filter((c) => !c.note && !c.upsell), upsell);
  pendingCards = [];
  return cards;
}

// ---------------------------------------------------------------- kitchen tracker

function trackerHtml(orderId) {
  return `<div class="tracker" data-order="${escapeHtml(orderId)}">
      <ol class="steps">${KITCHEN_STEPS.map(([k, e, label]) => `<li data-step="${k}"><span class="dot">${e}</span><span>${label}</span></li>`).join("")}</ol>
      <p class="tracker-note">Sending to the kitchen…</p></div>`;
}

const TRACKER_NOTE = {
  received: () => "The kitchen has your order.",
  preparing: (t) => `Being prepared · about ${Math.max(1, t.ready_in_minutes - Math.floor(t.age_seconds / 60))} min`,
  ready: (t) => (t.table ? `Ready! On its way to table ${t.table}.` : "Ready! Collect it at the counter."),
  served: () => "Served. Enjoy your meal!",
};

function paintTrackers(t) {
  const at = ["received", "preparing", "ready", "served"].indexOf(t.status);
  $$(`.tracker[data-order="${CSS.escape(t.order_id)}"]`).forEach((el) => {
    $$(".steps li", el).forEach((li, i) => {
      li.classList.toggle("done", i < at || at === 3);
      li.classList.toggle("current", i === at);
    });
    $(".tracker-note", el).textContent = TRACKER_NOTE[t.status](t);
    el.dataset.status = t.status;
  });
}

function trackOrder(orderId) {
  if (!orderId || trackers[orderId]) return;
  let last = "";
  const poll = async () => {
    const res = await fetch(`/api/orders/${encodeURIComponent(orderId)}`);
    if (!res.ok) return;
    const t = await res.json();
    paintTrackers(t);
    if (t.status !== last && last && (t.status === "ready" || t.status === "preparing")) kitchenNews(t);
    last = t.status;
    if (t.status === "served") stopTracking(orderId);
  };
  trackers[orderId] = setInterval(poll, 2000);
  setTimeout(poll, 50);
}

function stopTracking(orderId) {
  clearInterval(trackers[orderId]);
  delete trackers[orderId];
}

function kitchenNews(t) {
  const text = t.status === "ready"
    ? `🛎️ Your order ${t.order_id} is ready${t.table ? `, on its way to table ${t.table}` : ""}!`
    : `👩‍🍳 The kitchen has started on your order ${t.order_id}.`;
  const div = document.createElement("div");
  div.className = "kitchen-news";
  div.textContent = text;
  els.messages.appendChild(div);
  scrollToEnd(els.messages);
  if (!els.voice.hidden) {
    els.voiceReply.textContent = text.replace(/^\S+ /, "");
    if (speakReplies && window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(text.replace(/^\S+ /, "")));
  }
}

// ---------------------------------------------------------------- quick replies
// Like a waiter's prompts: they follow where the conversation is.

function setReplies(list) {
  els.replies.innerHTML = list
    .map((r) => `<button class="chip ${r.main ? "chip-main" : ""}" data-say="${escapeHtml(r.say)}">${escapeHtml(r.label)}</button>`)
    .join("");
}

function moodReplies() {
  return Object.entries(moods).map(([k, m]) => ({ label: `${m.emoji} ${m.label}`, say: MOOD_SAY[k] || m.label }));
}

function updateReplies() {
  const state = lastState;
  const last = (n) => turnResults.filter(([name]) => name === n).map(([, r]) => r).pop();
  const added = last("add_item");
  if (state.order_status === "placed") {
    setReplies([{ label: "Where's my order?", say: "Where's my order?", main: true }, { label: "My past orders", say: "What did I order before?" }]);
  } else if (state.order_status === "reviewing") {
    setReplies([{ label: "✓ Confirm", say: "Confirm", main: true }, { label: "Add something else", say: "Show me the menu" }]);
  } else if (added && added.status === "added" && (added.upgrades || []).length) {
    const [first, ...others] = added.upgrades;
    setReplies([
      { label: `Yes, ${first.pitch} (+${money(first.price)})`, say: "Yes please", main: true },
      ...others.map((u) => ({ label: `${u.name} (+${money(u.price)})`, say: `Upgrade the ${added.item}: ${u.name}` })),
      { label: "No thanks", say: "No thanks" },
    ]);
  } else if (last("get_guest_context") && !state.mood && !last("recommend")) {
    setReplies(moodReplies());
  } else if (last("recommend")) {
    const picks = (last("recommend").suggestions || []).map((p) => ({ label: `Add the ${p.item}`, say: `Add the ${p.item}` }));
    setReplies([...picks, { label: "Show the full menu", say: "Show me the menu" }]);
  } else if (Object.keys(state.cart || {}).length) {
    setReplies([
      { label: "That's all, thanks", say: "That's all", main: true },
      { label: "What goes with it?", say: "What goes with it?" },
      { label: "Show the menu", say: "Show me the menu" },
    ]);
  } else {
    setReplies([
      { label: "Hi!", say: "Hi!", main: true },
      ...moodReplies().slice(0, 3),
      { label: "My usual", say: "My usual, please" },
      { label: "Show the menu", say: "Show me the menu" },
    ]);
  }
}

function setBusy(on, agent) {
  busy = on;
  document.body.classList.toggle("busy", on);
  $$("[data-say], [data-composer] input, [data-composer] button[type=submit], .guest-opt, #new-session").forEach((b) => (b.disabled = on));
  els.typing.hidden = !on;
  if (on) {
    const a = agent || "cafe_host";
    $(".typing-dots", els.typing).dataset.agent = a;
    els.typingText.textContent = `${AGENT_LABEL[a] || a} is working…`;
    scrollToEnd(els.messages);
  }
}

// ---------------------------------------------------------------- agent map and trace

function renderAgentMap(tree) {
  const node = (a, root) => `
    <div class="agent-node ${root ? "root" : ""}" data-agent="${escapeHtml(a.name)}">
      <span class="calls" id="calls-${escapeHtml(a.name)}"></span>
      <div class="name">${escapeHtml(a.name).replace(/_/g, "_<wbr>")}</div>
      <div class="tools">${a.tools.length ? a.tools.map((t) => escapeHtml(t).replace(/_/g, "_<wbr>")).join(" · ") : "no tools"}</div>
    </div>`;
  els.agentMap.innerHTML = node(tree, true) + tree.sub_agents.map((a) => node(a, false)).join("");
}

function setActiveAgent(name) {
  $$(".agent-node").forEach((n) => n.classList.toggle("active", n.dataset.agent === name));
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

function clearTraceEmpty() {
  const empty = $(".trace-empty", els.trace);
  if (empty) empty.remove();
}

function traceItem(cls, html, agent) {
  clearTraceEmpty();
  const li = document.createElement("li");
  li.className = `tr ${cls}`;
  if (agent) li.dataset.agent = agent;
  li.innerHTML = html;
  els.trace.appendChild(li);
  scrollToEnd(els.trace);
}

function traceTurn(message) {
  clearTraceEmpty();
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
    body: JSON.stringify({ user_id: guestId(), table: table || null, ...contextChoice() }),
  });
  const data = await res.json();
  sessionId = data.session_id;
  Object.keys(trackers).forEach(stopTracking);
  turnResults = [];
  lastCart = {};
  callCounts = {};
  turnCount = 0;
  pendingCards = [];
  $$(".calls").forEach((b) => b.classList.remove("show"));
  els.trace.innerHTML = `<li class="trace-empty">Say something to the concierge to see the agents work.</li>`;
  welcome();
  renderState(data.state);
  renderContext(data.state.context);
  renderMenu();
  updateReplies();
  setActiveAgent("cafe_host");
  loadHistory();
}

function handle(evt, turnLi) {
  switch (evt.type) {
    case "transfer":
      setActiveAgent(evt.to);
      setBusy(true, evt.to);
      traceItem("transfer", `<span class="agent" data-agent="${escapeHtml(evt.from)}">${escapeHtml(evt.from)}</span><span class="arrow">→</span><span class="agent" data-agent="${escapeHtml(evt.to)}">${escapeHtml(evt.to)}</span> <span class="muted">handoff</span>`, evt.to);
      break;
    case "tool_call":
      setActiveAgent(evt.agent);
      setBusy(true, evt.agent);
      bumpCalls(evt.agent);
      traceItem("call", `<span class="agent">${escapeHtml(evt.agent)}</span> <span class="fn">${escapeHtml(evt.name)}</span><span class="args">${escapeHtml(compactArgs(evt.args))}</span>`, evt.agent);
      break;
    case "tool_result": {
      turnResults.push([evt.name, evt.response || {}]);
      pendingCards.push(...[].concat(cardFor(evt.name, evt.response || {}) || []));
      traceItem("result", `<details><summary>↳ ${resultSummary(evt.name, evt.response || {})}</summary><pre>${escapeHtml(JSON.stringify(evt.response, null, 2))}</pre></details>`, evt.agent);
      break;
    }
    case "state":
      traceItem("state", `state ← ${evt.changed.map((k) => `<span class="key">${escapeHtml(k)}</span>`).join("")}`);
      renderState(evt.state);
      break;
    case "message":
      setActiveAgent(evt.agent);
      addAgent(evt.agent, evt.text, takeCards());
      voiceHeard(evt.text);
      traceItem("message", `<span class="agent">${escapeHtml(evt.agent)}</span> replied to the guest`, evt.agent);
      break;
    case "error":
      addError(evt.message);
      traceItem("error", escapeHtml(evt.message));
      break;
    case "turn_start":
      renderContext(evt.context);
      break;
    case "done":
      if (pendingCards.length) addAgent(lastActiveAgent(), "", takeCards());
      if (turnLi) $(".ms", turnLi).textContent = `${evt.ms} ms`;
      renderState(evt.state);
      updateReplies();
      loadHistory();
      break;
  }
}

const lastActiveAgent = () => ($(".agent-node.active") || {}).dataset?.agent || "cafe_host";

async function send(text) {
  text = String(text || "").trim();
  if (!text || busy) return;
  if (!sessionId) await newSession();
  if (els.voice.hidden && currentView() !== "chat") showView("chat");
  addGuest(text);
  turnResults = [];
  $$("[data-composer] input").forEach((i) => (i.value = ""));
  setBusy(true);
  if (!els.voice.hidden) setVoiceState("thinking");
  const turnLi = traceTurn(text);
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, user_id: guestId(), message: text, ...contextChoice() }),
    });
    if (!res.ok || !res.body) throw new Error(`The server replied ${res.status}`);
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
    addError(String(err.message || err));
  } finally {
    setBusy(false);
    voiceTurnDone();
  }
}

// ---------------------------------------------------------------- voice chat
// Uses the browser's own speech recognition and speech synthesis, so the
// backend is the same for typed and spoken orders.

let recognizer = null;
let voiceReplyText = "";
let speakReplies = localStorage.getItem("cafe_speak") !== "off";

function setVoiceState(s) {
  els.voice.dataset.state = s;
  const status = {
    idle: SpeechRecognition ? "Tap the mic and tell me what you’d like." : "Voice input isn’t supported in this browser. Try Chrome or Safari, or type instead.",
    listening: "AI is listening…",
    thinking: "Thinking…",
    speaking: "Speaking…",
  }[s];
  els.voiceStatus.textContent = status;
  els.micBtn.setAttribute("aria-label", s === "listening" ? "Stop listening" : "Start listening");
}

function openVoice() {
  if (busy) return;
  els.voice.hidden = false;
  els.voiceTranscript.textContent = "";
  els.voiceReply.textContent = "";
  setVoiceState("idle");
  els.micBtn.focus();
  if (SpeechRecognition) startListening();
}

function closeVoice(then) {
  stopListening();
  if (window.speechSynthesis) speechSynthesis.cancel();
  els.voice.hidden = true;
  if (then) showView(then);
}

function startListening() {
  if (!SpeechRecognition || busy || els.voice.hidden) {
    if (!SpeechRecognition) setVoiceState("idle");
    return;
  }
  if (window.speechSynthesis) speechSynthesis.cancel();
  stopListening();
  const rec = new SpeechRecognition();
  rec.lang = navigator.language || "en-GB";
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  let finalText = "";
  rec.onresult = (e) => {
    let interim = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i];
      if (r.isFinal) finalText += r[0].transcript;
      else interim += r[0].transcript;
    }
    els.voiceTranscript.textContent = `“${(finalText + interim).trim()}”`;
  };
  rec.onerror = (e) => {
    if (e.error === "not-allowed" || e.error === "service-not-allowed") {
      els.voiceStatus.textContent = "Microphone access was blocked. Allow it in the browser to talk.";
    }
  };
  rec.onend = () => {
    recognizer = null;
    if (finalText.trim()) {
      els.voiceReply.textContent = "";
      send(finalText.trim());
    } else if (els.voice.dataset.state === "listening") {
      setVoiceState("idle");
    }
  };
  recognizer = rec;
  setVoiceState("listening");
  try {
    rec.start();
  } catch {
    setVoiceState("idle");
  }
}

function stopListening() {
  if (recognizer) {
    const r = recognizer;
    recognizer = null;
    r.onend = null;
    try { r.abort(); } catch { /* already stopped */ }
  }
  if (els.voice.dataset.state === "listening") setVoiceState("idle");
}

function voiceHeard(text) {
  if (els.voice.hidden) return;
  voiceReplyText += (voiceReplyText ? " " : "") + plainText(text);
  els.voiceReply.textContent = voiceReplyText;
}

function voiceTurnDone() {
  if (els.voice.hidden) return;
  const text = voiceReplyText;
  voiceReplyText = "";
  const listenAgain = () => {
    if (!els.voice.hidden && lastState.order_status !== "placed") startListening();
    else setVoiceState("idle");
  };
  if (text && speakReplies && window.speechSynthesis) {
    const u = new SpeechSynthesisUtterance(text.slice(0, 600));
    u.lang = navigator.language || "en-GB";
    u.rate = 1.04;
    u.onend = listenAgain;
    u.onerror = () => setVoiceState("idle");
    setVoiceState("speaking");
    speechSynthesis.speak(u);
  } else if (SpeechRecognition) {
    listenAgain();
  } else {
    setVoiceState("idle");
  }
}

function toggleListening() {
  if (els.voice.dataset.state === "listening") stopListening();
  else startListening();
}

// ---------------------------------------------------------------- wiring

$$("[data-composer]").forEach((form) =>
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    send($("input", form).value);
  }),
);

document.addEventListener("click", (e) => {
  const say = e.target.closest("[data-say]");
  if (say && !say.disabled) {
    if (say.closest("#cart-sheet")) closeSheet();
    send(say.dataset.say);
    return;
  }
  const view = e.target.closest("[data-view]");
  if (view) {
    closeSheet();
    showView(view.dataset.view);
    return;
  }
  const open = e.target.closest("[data-open]");
  if (open) {
    if (open.dataset.open === "cart") openSheet();
    if (open.dataset.open === "voice") openVoice();
    return;
  }
  const close = e.target.closest("[data-close]");
  if (close) {
    if (close.dataset.close === "cart") closeSheet();
    if (close.dataset.close === "voice") closeVoice(close.dataset.then);
    return;
  }
  const filter = e.target.closest("[data-filter]");
  if (filter) {
    menuFilter = filter.dataset.filter;
    renderMenu();
    return;
  }
  const guest = e.target.closest("[data-guest]");
  if (guest && !busy && guest.dataset.guest !== choice.guest) {
    choice.guest = guest.dataset.guest;
    renderGuests();
    newSession();
    return;
  }
  const time = e.target.closest("[data-time]");
  if (time) {
    choice.time = time.dataset.time;
    setSeg(els.timeSeg, "time", choice.time);
    previewContext();
    return;
  }
  const weather = e.target.closest("[data-weather]");
  if (weather) {
    choice.weather = weather.dataset.weather;
    setSeg(els.weatherSeg, "weather", choice.weather);
    previewContext();
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (!els.cartSheet.hidden) closeSheet();
  else if (!els.voice.hidden) closeVoice();
});

$("#new-session").addEventListener("click", () => !busy && newSession().then(() => showView("home")));
$("#voice-orb").addEventListener("click", toggleListening);
els.micBtn.addEventListener("click", toggleListening);
els.speakToggle.setAttribute("aria-pressed", String(speakReplies));
els.speakToggle.addEventListener("click", () => {
  speakReplies = !speakReplies;
  localStorage.setItem("cafe_speak", speakReplies ? "on" : "off");
  els.speakToggle.setAttribute("aria-pressed", String(speakReplies));
  if (!speakReplies && window.speechSynthesis) speechSynthesis.cancel();
});
els.showState.addEventListener("change", () => (els.stateJson.hidden = !els.showState.checked));
WIDE.addEventListener("change", placeAgentsPanel);
window.addEventListener("hashchange", () => showView(location.hash.slice(1)));

(async function init() {
  if (table) {
    els.tableBadge.textContent = `Table ${table}`;
    els.tableBadge.hidden = false;
    document.body.classList.add("has-table");
  }
  placeAgentsPanel();
  showView(location.hash.slice(1) || "home");
  welcome();
  setSeg(els.timeSeg, "time", choice.time);
  try {
    const info = await (await fetch("/api/info")).json();
    $$("[data-mode-badge]").forEach((b) => {
      b.textContent = info.mode === "gemini" ? `Gemini · ${info.model}` : "Offline demo model";
      b.classList.remove("gemini", "offline");
      b.classList.add(info.mode);
      b.title = info.mode === "gemini"
        ? "The agents are running on Gemini."
        : "No Gemini key is set, so a rule-based stand-in model drives the agents. Everything else is real ADK.";
    });
    renderAgentMap(info.agents);
    const g = await (await fetch("/api/guests")).json();
    guests = g.guests;
    renderGuests();
    els.weatherSeg.innerHTML += Object.entries(g.weather_presets)
      .map(([k, label]) => `<button type="button" role="radio" data-weather="${escapeHtml(k)}">${PRESET_EMOJI[k] || ""} ${escapeHtml(label)}</button>`)
      .join("");
    setSeg(els.weatherSeg, "weather", choice.weather);
    await loadMenu();
    await newSession();
  } catch (err) {
    addError(`Could not reach the server: ${err.message || err}`);
  }
})();

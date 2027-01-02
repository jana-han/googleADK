"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const STORAGE_KEY = "order-assistant-session";
  const SUGGESTIONS = [
    "Show me the menu",
    "Hi, I'm Priya. I like spicy food.",
    "Add two Veggie Wraps",
  ];
  const ASK_SUMMARY = "That's all. Please summarise my order.";
  const ASK_MORE = "What goes well with my order?";
  const mobile = window.matchMedia("(max-width: 860px)");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  const el = {
    stream: $("stream"),
    welcome: $("welcome"),
    chips: $("chips"),
    demoNote: $("demo-note"),
    messages: $("messages"),
    composer: $("composer"),
    input: $("input"),
    send: $("send"),
    mode: $("mode"),
    toggle: $("toggle"),
    count: $("count"),
    scrim: $("scrim"),
    order: $("order"),
    orderTitle: $("order-title"),
    orderSub: $("order-sub"),
    orderFor: $("order-for"),
    taste: $("taste"),
    empty: $("empty"),
    lines: $("lines"),
    totalBlock: $("total-block"),
    total: $("total"),
    actions: $("actions"),
    summarise: $("summarise"),
    askMore: $("ask-more"),
    picks: $("picks"),
    picksList: $("picks-list"),
    menu: $("menu"),
    menuList: $("menu-list"),
    reset: $("reset"),
  };

  const state = {
    sessionId: loadSessionId(),
    busy: false,
    rendered: 0,
    lastAgent: null,
    lastQuantities: null,
    menuTouched: false,
    menuSeen: false,
  };

  function loadSessionId() {
    try {
      const saved = sessionStorage.getItem(STORAGE_KEY);
      if (saved) return saved;
    } catch (error) {
      /* Storage can be blocked. A fresh id per page load still works. */
    }
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    const id = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    try {
      sessionStorage.setItem(STORAGE_KEY, id);
    } catch (error) {
      /* Ignore. */
    }
    return id;
  }

  async function api(path, body) {
    const options = body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const response = await fetch(path, options);
    let payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      /* Fall through to the generic message. */
    }
    if (!response.ok) {
      const detail = payload && typeof payload.detail === "string" ? payload.detail : null;
      throw new Error(detail || "That didn't go through. Try again.");
    }
    return payload;
  }

  /* ---------- Message text ---------- */

  function appendInline(parent, text) {
    for (const part of text.split(/(\*\*[^*]+\*\*)/)) {
      if (/^\*\*[^*]+\*\*$/.test(part)) {
        const strong = document.createElement("strong");
        strong.textContent = part.slice(2, -2);
        parent.append(strong);
      } else if (part) {
        parent.append(part);
      }
    }
  }

  // Builds DOM nodes from text. Nothing from the server is ever parsed as HTML.
  function renderText(container, text) {
    let list = null;
    for (const line of text.split("\n")) {
      const bullet = /^\s*[*\-•]\s+(.*)$/.exec(line);
      if (bullet) {
        if (!list) {
          list = document.createElement("ul");
          container.append(list);
        }
        const item = document.createElement("li");
        appendInline(item, bullet[1]);
        list.append(item);
      } else {
        list = null;
        if (!line.trim()) continue;
        const paragraph = document.createElement("p");
        appendInline(paragraph, line);
        container.append(paragraph);
      }
    }
  }

  function addMessage(message) {
    const item = document.createElement("li");
    const role = message.role === "user" ? "user" : message.role === "error" ? "error" : "assistant";
    item.className = `msg ${role}`;

    const previous = el.messages.lastElementChild;
    if (!previous || !previous.classList.contains(role)) item.classList.add("gap");

    const showSpeaker = role === "assistant" && message.agent && message.agent !== state.lastAgent;
    if (showSpeaker) {
      const speaker = document.createElement("span");
      speaker.className = "speaker";
      speaker.textContent = message.agent;
      item.append(speaker);
    }
    if (role === "assistant") state.lastAgent = message.agent || null;
    if (role === "user") state.lastAgent = null;

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    if (role === "error") bubble.setAttribute("role", "alert");
    renderText(bubble, message.text);
    item.append(bubble);
    el.messages.append(item);
    return item;
  }

  function addTyping() {
    const item = document.createElement("li");
    item.className = "msg assistant gap typing-row";
    item.setAttribute("aria-label", "The assistant is typing");
    const bubble = document.createElement("div");
    bubble.className = "bubble typing";
    for (let i = 0; i < 3; i += 1) bubble.append(document.createElement("i"));
    item.append(bubble);
    el.messages.append(item);
    return item;
  }

  function scrollToEnd() {
    el.stream.scrollTo({ top: el.stream.scrollHeight, behavior: reducedMotion.matches ? "auto" : "smooth" });
  }

  function syncConversation(messages) {
    if (messages.length < state.rendered) {
      el.messages.replaceChildren();
      state.rendered = 0;
      state.lastAgent = null;
    }
    for (const message of messages.slice(state.rendered)) addMessage(message);
    state.rendered = messages.length;
    el.welcome.hidden = messages.length > 0;
    scrollToEnd();
  }

  /* ---------- Order card ---------- */

  function money(order, amount) {
    return `${order.currency}${amount}`;
  }

  function makeDigit(value) {
    const digit = document.createElement("span");
    digit.className = "digit";
    digit.setAttribute("aria-hidden", "true");
    const reel = document.createElement("span");
    reel.className = "reel";
    for (let n = 0; n <= 9; n += 1) {
      const face = document.createElement("span");
      face.textContent = String(n);
      reel.append(face);
    }
    reel.style.setProperty("--n", String(value));
    digit.append(reel);
    return digit;
  }

  // Each digit is a reel of 0 to 9. Changing the total slides the reels to the new digits.
  function setTotal(text) {
    const shape = text.replace(/\d/g, "9");
    el.total.setAttribute("aria-label", `Total ${text}`);
    if (el.total.dataset.shape !== shape) {
      el.total.dataset.shape = shape;
      el.total.replaceChildren(
        ...Array.from(text, (char) => {
          if (/\d/.test(char)) return makeDigit(0);
          const mark = document.createElement("span");
          mark.setAttribute("aria-hidden", "true");
          mark.textContent = char;
          return mark;
        }),
      );
    }
    const reels = el.total.querySelectorAll(".reel");
    const digits = Array.from(text).filter((char) => /\d/.test(char));
    requestAnimationFrame(() => {
      reels.forEach((reel, index) => reel.style.setProperty("--n", digits[index]));
    });
  }

  function makeRow(name, price, label, onAdd) {
    const row = document.createElement("li");
    row.className = "row";
    const text = document.createElement("div");
    text.className = "row-text";
    const title = document.createElement("div");
    title.className = "row-name";
    title.textContent = name;
    const cost = document.createElement("div");
    cost.className = "row-price";
    cost.textContent = price;
    text.append(title, cost);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "add";
    button.textContent = label;
    button.setAttribute("aria-label", `${label} ${name}`);
    button.addEventListener("click", onAdd);
    row.append(text, button);
    return row;
  }

  function renderOrder(order, menu) {
    const items = order.items;
    const isEmpty = items.length === 0;

    el.orderSub.hidden = !order.name;
    el.orderFor.textContent = order.name ? `For ${order.name}` : "";
    el.taste.hidden = !order.taste;
    el.taste.textContent = order.taste || "";

    el.empty.hidden = !isEmpty;
    el.totalBlock.hidden = isEmpty;
    el.actions.hidden = isEmpty;

    const previous = state.lastQuantities;
    el.lines.replaceChildren(
      ...items.map((item) => {
        const line = document.createElement("li");
        line.className = "line";
        if (previous && previous[item.name] !== item.quantity) line.classList.add("changed");
        const text = document.createElement("div");
        const name = document.createElement("div");
        name.className = "line-name";
        name.textContent = item.name;
        text.append(name);
        if (item.quantity > 1) {
          const meta = document.createElement("div");
          meta.className = "line-meta";
          meta.textContent = `${item.quantity} × ${money(order, item.unit_price)}`;
          text.append(meta);
        }
        const price = document.createElement("div");
        price.className = "line-price";
        price.textContent = money(order, item.line_total);
        line.append(text, price);
        return line;
      }),
    );
    state.lastQuantities = Object.fromEntries(items.map((item) => [item.name, item.quantity]));

    setTotal(money(order, isEmpty ? "0.00" : order.total));

    el.picks.hidden = order.suggested.length === 0;
    el.picksList.replaceChildren(
      ...order.suggested.map((item) =>
        makeRow(item.name, money(order, item.price), "Add", () => send(`Add one ${item.name}.`)),
      ),
    );
    el.askMore.hidden = order.suggested.length > 0;

    if (!state.menuSeen) {
      el.menuList.replaceChildren(
        ...menu.map((item) =>
          makeRow(item.name, money(order, item.price), "Add", () => send(`Add one ${item.name}.`)),
        ),
      );
      state.menuSeen = true;
    }
    if (!state.menuTouched) el.menu.open = isEmpty;

    el.count.hidden = order.item_count === 0;
    el.count.textContent = String(order.item_count);
    el.toggle.setAttribute(
      "aria-label",
      order.item_count ? `Order, ${order.item_count} items, ${money(order, order.total)}` : "Order, empty",
    );
    el.reset.hidden = isEmpty && state.rendered === 0;
  }

  function applySnapshot(snapshot) {
    el.mode.hidden = false;
    el.mode.textContent = snapshot.mode === "demo" ? "Demo" : "Live";
    el.demoNote.hidden = snapshot.mode !== "demo";
    syncConversation(snapshot.messages);
    renderOrder(snapshot.order, snapshot.menu);
    setBusy(state.busy);
  }

  /* ---------- Sending ---------- */

  function setBusy(busy) {
    state.busy = busy;
    el.send.disabled = busy || el.input.value.trim() === "";
    el.summarise.disabled = busy;
    el.askMore.disabled = busy;
    for (const button of document.querySelectorAll(".add, .chip")) button.disabled = busy;
  }

  async function send(text) {
    const message = text.trim();
    if (!message || state.busy) return;
    setBusy(true);
    el.welcome.hidden = true;
    closeSheet();

    const pending = addMessage({ role: "user", text: message });
    state.lastAgent = null;
    const typing = addTyping();
    scrollToEnd();
    el.input.value = "";

    try {
      const snapshot = await api("/api/chat", { session_id: state.sessionId, message });
      pending.remove();
      typing.remove();
      state.lastAgent = null;
      // Rebuild from the server's copy so the list always matches what it holds.
      el.messages.replaceChildren();
      state.rendered = 0;
      applySnapshot(snapshot);
    } catch (error) {
      typing.remove();
      pending.remove();
      addMessage({ role: "error", text: error.message });
      el.input.value = message;
      scrollToEnd();
    } finally {
      setBusy(false);
      el.input.focus({ preventScroll: true });
    }
  }

  async function startOver() {
    if (state.busy) return;
    closeSheet();
    const snapshot = await api("/api/reset", { session_id: state.sessionId });
    state.lastQuantities = null;
    state.menuTouched = false;
    el.messages.replaceChildren();
    state.rendered = 0;
    state.lastAgent = null;
    applySnapshot(snapshot);
    el.input.focus({ preventScroll: true });
  }

  /* ---------- Order sheet on small screens ---------- */

  function openSheet() {
    el.order.classList.add("open");
    el.scrim.hidden = false;
    el.toggle.setAttribute("aria-expanded", "true");
    el.orderTitle.focus({ preventScroll: true });
  }

  function closeSheet() {
    if (!el.order.classList.contains("open")) return;
    el.order.classList.remove("open");
    el.scrim.hidden = true;
    el.toggle.setAttribute("aria-expanded", "false");
    el.toggle.focus({ preventScroll: true });
  }

  /* ---------- Wiring ---------- */

  for (const suggestion of SUGGESTIONS) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.textContent = suggestion;
    chip.addEventListener("click", () => send(suggestion));
    el.chips.append(chip);
  }

  el.composer.addEventListener("submit", (event) => {
    event.preventDefault();
    send(el.input.value);
  });
  el.input.addEventListener("input", () => setBusy(state.busy));
  el.summarise.addEventListener("click", () => send(ASK_SUMMARY));
  el.askMore.addEventListener("click", () => send(ASK_MORE));
  el.reset.addEventListener("click", startOver);
  el.menu.querySelector("summary").addEventListener("click", () => {
    state.menuTouched = true; // once the person opens or closes it, we stop doing it for them
  });
  el.toggle.addEventListener("click", () => (el.order.classList.contains("open") ? closeSheet() : openSheet()));
  el.scrim.addEventListener("click", closeSheet);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSheet();
  });
  mobile.addEventListener("change", () => {
    if (!mobile.matches) {
      el.order.classList.remove("open");
      el.scrim.hidden = true;
      el.toggle.setAttribute("aria-expanded", "false");
    }
  });

  api(`/api/state?session_id=${encodeURIComponent(state.sessionId)}`)
    .then(applySnapshot)
    .catch((error) => addMessage({ role: "error", text: error.message }));
})();

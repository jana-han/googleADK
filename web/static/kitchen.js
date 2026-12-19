// Kitchen screen: polls the kitchen's tickets and moves them along.
const NEXT = { received: ["preparing", "Start preparing"], preparing: ["ready", "Mark ready"], ready: ["served", "Served"] };
const EMOJI = {
  "Butter Croissant": "🥐", "Avocado Toast": "🥑", "Bacon & Egg Roll": "🥓", "Spicy Chicken Burger": "🍔",
  "Classic Beef Burger": "🍔", "Jalapeño Halloumi Wrap": "🌯", "Veggie Wrap": "🌯", "Margherita Flatbread": "🍕",
  "Tomato Basil Soup": "🍅", "Fries": "🍟", "Peri-Peri Fries": "🍟", "Side Salad": "🥗", "Cola": "🥤",
  "Iced Tea": "🍹", "Mango Lassi": "🥭", "Flat White": "☕", "Cappuccino": "☕", "Hot Chocolate": "🍫",
  "Iced Latte": "🧋", "Fresh Lemonade": "🍋", "Chocolate Brownie": "🍫", "Lemon Cheesecake": "🍰",
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const seen = new Set();
let first = true;

function age(sec) {
  const m = Math.floor(sec / 60);
  return m ? `${m} min ${sec % 60}s` : `${sec}s`;
}

function line(key, qty) {
  const m = key.match(/^(.+) \(([^()]+)\)$/);
  const [item, up] = m ? [m[1], m[2]] : [key, ""];
  return `<li><span class="q">${qty}×</span><span class="e">${EMOJI[item] || "🍽️"}</span><span>${esc(item)}${up ? ` <span class="up-tag">${esc(up)}</span>` : ""}</span></li>`;
}

function ticket(t) {
  const next = NEXT[t.status];
  const isNew = !seen.has(t.order_id) && !first;
  seen.add(t.order_id);
  return `<article class="ticket ${isNew ? "new" : ""} ${t.age_seconds > 600 && t.status !== "ready" ? "late" : ""}">
      <header><span class="tbl">${t.table ? `Table ${esc(t.table)}` : "Counter"}</span><span class="oid">${esc(t.order_id)}</span></header>
      <div class="meta">${t.guest ? esc(t.guest) + " · " : ""}${age(t.age_seconds)} ago · ${t.ready_in_minutes} min quoted</div>
      <ul class="lines">${Object.entries(t.items).map(([k, q]) => line(k, q)).join("")}</ul>
      ${next ? `<button class="btn ${t.status === "ready" ? "btn-soft" : "btn-amber"}" data-id="${esc(t.order_id)}" data-to="${next[0]}">${next[1]}</button>` : ""}
    </article>`;
}

async function refresh() {
  try {
    const { tickets } = await (await fetch("/api/kitchen")).json();
    for (const lane of document.querySelectorAll(".lane")) {
      const mine = tickets.filter((t) => t.status === lane.dataset.lane);
      lane.querySelector(".tickets").innerHTML = mine.length ? mine.map(ticket).join("") : `<p class="empty">Nothing here.</p>`;
      lane.querySelector(".count").textContent = mine.length || "";
    }
    first = false;
    document.getElementById("live").classList.remove("off");
  } catch {
    document.getElementById("live").classList.add("off");
  }
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-to]");
  if (!b) return;
  b.disabled = true;
  await fetch(`/api/kitchen/${encodeURIComponent(b.dataset.id)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status: b.dataset.to }),
  });
  refresh();
});

refresh();
setInterval(refresh, 2000);

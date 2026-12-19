"""Past orders and guest profiles, kept in SQLite.

Each placed order is saved with when it was placed (time of day, weekday) and
the weather. From that we work out a guest's usual order for each time of day:
"Priya usually has a Flat White and a Croissant in the morning".

The database file is CAFE_DB_PATH (default: a file in the temp directory).
On Cloud Run that disk is wiped on restart: use Firestore or Cloud SQL there.
"""

import json
import math
import os
import sqlite3
import tempfile
import threading
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from .menu import is_line, price_of

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id  TEXT PRIMARY KEY,
    user_id   TEXT NOT NULL,
    items     TEXT NOT NULL,      -- JSON {item: quantity}
    total     REAL NOT NULL,
    placed_at TEXT NOT NULL,      -- guest's local time, ISO
    period    TEXT NOT NULL,      -- morning / lunch / afternoon / evening
    weekday   TEXT NOT NULL,
    weather   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS orders_by_user ON orders (user_id, placed_at);
CREATE TABLE IF NOT EXISTS profiles (
    user_id TEXT PRIMARY KEY,
    name    TEXT NOT NULL DEFAULT '',
    taste   TEXT NOT NULL DEFAULT ''
);
"""

# An item is part of the usual when it is in at least this share of the
# guest's orders at that time of day, and in at least MIN_TIMES of them.
USUAL_SHARE = 0.5
MIN_TIMES = 2


class OrderHistory:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    # ------------------------------------------------------------ writes

    def add_order(
        self,
        user_id: str,
        order_id: str,
        items: dict,
        total: float,
        placed_at: str,
        period: str,
        weekday: str,
        weather: str = "",
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (order_id, user_id, json.dumps(items), total, placed_at, period, weekday, weather),
            )

    def save_profile(self, user_id: str, name: str = "", taste: str = "") -> None:
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO profiles (user_id, name, taste) VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                     name = CASE WHEN excluded.name != '' THEN excluded.name ELSE profiles.name END,
                     taste = CASE WHEN excluded.taste != '' THEN excluded.taste ELSE profiles.taste END""",
                (user_id, name, taste),
            )

    # ------------------------------------------------------------ reads

    def profile(self, user_id: str) -> dict:
        with self._lock:
            row = self._db.execute(
                "SELECT name, taste FROM profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
        return {"name": row["name"], "taste": row["taste"]} if row else {"name": "", "taste": ""}

    def orders(self, user_id: str, limit: int | None = None) -> list[dict]:
        sql = "SELECT * FROM orders WHERE user_id = ? ORDER BY placed_at DESC"
        args: tuple = (user_id,)
        if limit:
            sql += " LIMIT ?"
            args += (limit,)
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [
            {
                "order_id": r["order_id"],
                "items": json.loads(r["items"]),
                "total": r["total"],
                "placed_at": r["placed_at"],
                "period": r["period"],
                "weekday": r["weekday"],
                "weather": r["weather"],
            }
            for r in rows
        ]

    def insights(self, user_id: str, period: str) -> dict:
        """What we know about this guest's habits, for this time of day."""
        orders = self.orders(user_id)
        in_period = [o for o in orders if o["period"] == period]
        item_counts: Counter = Counter()
        for o in orders:
            item_counts.update(i for i in o["items"] if is_line(i))
        return {
            "visits": len(orders),
            "last_order": _summary(orders[0]) if orders else None,
            "usual": usual_order(in_period, period),
            "usual_by_period": {
                p: usual_order([o for o in orders if o["period"] == p], p)
                for p in ("morning", "lunch", "afternoon", "evening")
            },
            "favourites": [
                {"item": item, "times": n} for item, n in item_counts.most_common(5) if n >= MIN_TIMES
            ],
            "orders_this_period": len(in_period),
        }


def usual_order(orders: list[dict], period: str) -> dict | None:
    """The items a guest orders most of the time at this time of day."""
    if len(orders) < MIN_TIMES:
        return None
    in_orders: Counter = Counter()
    quantities: dict[str, Counter] = {}
    for o in orders:
        for item, qty in o["items"].items():
            if not is_line(item):
                continue
            in_orders[item] += 1
            quantities.setdefault(item, Counter())[qty] += 1
    needed = max(MIN_TIMES, math.ceil(USUAL_SHARE * len(orders)))
    items = {
        item: quantities[item].most_common(1)[0][0]
        for item, n in in_orders.most_common()
        if n >= needed
    }
    if not items:
        return None
    return {
        "period": period,
        "items": items,
        "times": min(in_orders[i] for i in items),
        "counts": {i: in_orders[i] for i in items},
        "out_of": len(orders),
        "total": round(sum(price_of(i) * q for i, q in items.items()), 2),
    }


def _summary(order: dict) -> dict:
    return {k: order[k] for k in ("items", "total", "placed_at", "period", "weekday")}


# ---------------------------------------------------------------------------
# One store per process
# ---------------------------------------------------------------------------

_store: OrderHistory | None = None
_store_lock = threading.Lock()


def get_store() -> OrderHistory:
    global _store
    with _store_lock:
        path = os.getenv("CAFE_DB_PATH") or str(Path(tempfile.gettempdir()) / "corner_cafe.db")
        if _store is None or _store.path != path:
            _store = OrderHistory(path)
        return _store


# ---------------------------------------------------------------------------
# Demo guests with a few weeks of history, so the feature shows straight away
# ---------------------------------------------------------------------------

DEMO_GUESTS = {
    "demo-priya": {
        "name": "Priya",
        "taste": "spicy",
        "about": "Regular. Coffee and a croissant most mornings, a spicy burger at lunch.",
        # (days ago, "HH:MM", items, weather)
        "orders": [
            (1, "08:10", {"Flat White": 1, "Butter Croissant": 1}, "7°C and rainy"),
            (2, "12:40", {"Spicy Chicken Burger": 1, "Peri-Peri Fries": 1, "Mango Lassi": 1}, "9°C and cloudy"),
            (3, "08:25", {"Flat White": 1, "Butter Croissant": 1}, "6°C and sunny"),
            (5, "13:05", {"Spicy Chicken Burger": 1, "Peri-Peri Fries": 1}, "11°C and cloudy"),
            (6, "16:20", {"Iced Latte": 1, "Chocolate Brownie": 1}, "14°C and sunny"),
            (8, "08:05", {"Flat White": 1, "Butter Croissant": 1}, "5°C and rainy"),
            (9, "12:15", {"Jalapeño Halloumi Wrap": 1, "Mango Lassi": 1}, "10°C and rainy"),
            (10, "08:40", {"Flat White": 2}, "8°C and cloudy"),
            (12, "12:50", {"Spicy Chicken Burger": 1, "Peri-Peri Fries": 1, "Mango Lassi": 1}, "12°C and sunny"),
            (13, "16:05", {"Iced Latte": 1}, "15°C and sunny"),
            (15, "08:15", {"Flat White": 1, "Butter Croissant": 1}, "4°C and sunny"),
            (16, "13:20", {"Spicy Chicken Burger": 1, "Peri-Peri Fries": 1, "Cola": 1}, "9°C and rainy"),
        ],
    },
    "demo-sam": {
        "name": "Sam",
        "taste": "vegetarian",
        "about": "Vegetarian regular. Cappuccino and avocado toast, soup on cold days.",
        "orders": [
            (1, "09:00", {"Cappuccino": 1, "Avocado Toast": 1}, "6°C and cloudy"),
            (2, "12:30", {"Tomato Basil Soup": 1, "Side Salad": 1}, "5°C and rainy"),
            (4, "09:20", {"Cappuccino": 1, "Avocado Toast": 1}, "8°C and sunny"),
            (5, "19:10", {"Margherita Flatbread": 1, "Fresh Lemonade": 1}, "10°C and cloudy"),
            (7, "12:10", {"Tomato Basil Soup": 1, "Side Salad": 1}, "4°C and rainy"),
            (9, "09:05", {"Cappuccino": 1, "Butter Croissant": 1}, "7°C and cloudy"),
            (11, "12:45", {"Veggie Wrap": 1, "Iced Tea": 1}, "13°C and sunny"),
            (12, "19:30", {"Margherita Flatbread": 1, "Side Salad": 1}, "9°C and rainy"),
            (14, "12:20", {"Tomato Basil Soup": 1}, "3°C and snowing"),
        ],
    },
}


def seed_demo_guests(store: OrderHistory, today: datetime | None = None) -> None:
    """Adds the demo guests' history once. Dates count back from today."""
    from .context import period_for

    today = today or datetime.now()
    for user_id, guest in DEMO_GUESTS.items():
        store.save_profile(user_id, guest["name"], guest["taste"])
        if store.orders(user_id, limit=1):
            continue
        for n, (days_ago, hhmm, items, weather) in enumerate(guest["orders"]):
            hour, minute = map(int, hhmm.split(":"))
            when = (today - timedelta(days=days_ago)).replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            store.add_order(
                user_id=user_id,
                order_id=f"CC-D{user_id[5:7].upper()}{n:02d}",
                items=items,
                total=round(sum(price_of(i) * q for i, q in items.items()), 2),
                placed_at=when.strftime("%Y-%m-%dT%H:%M"),
                period=period_for(hour, minute),
                weekday=when.strftime("%A"),
                weather=weather,
            )

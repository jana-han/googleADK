"""The kitchen: placed orders become tickets that move through
received -> preparing -> ready -> served.

The kitchen screen (/kitchen) moves tickets along by hand. For the demo they
also move on by themselves (CAFE_KITCHEN_AUTO, on by default), a few seconds
per step, so a guest sees their order go from "sent to the kitchen" to "ready"
without anyone in the kitchen. Tickets share the SQLite file with the order
history (CAFE_DB_PATH).
"""

import json
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

STATUSES = ["received", "preparing", "ready", "served"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    order_id   TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    guest      TEXT NOT NULL DEFAULT '',
    table_no   TEXT NOT NULL DEFAULT '',
    items      TEXT NOT NULL,          -- JSON {line: quantity}
    total      REAL NOT NULL,
    status     TEXT NOT NULL,
    created_at REAL NOT NULL,          -- unix time
    updated_at REAL NOT NULL,
    ready_in   INTEGER NOT NULL        -- minutes quoted to the guest
);
"""


def _auto() -> bool:
    return os.getenv("CAFE_KITCHEN_AUTO", "on").lower() not in ("0", "off", "false", "no")


def _auto_status(ticket: dict, now: float) -> str:
    """Demo timing: preparing after 5 s, ready 3 s per item later (at most 25 s)."""
    elapsed = now - ticket["created_at"]
    items = sum(ticket["items"].values())
    if elapsed >= 5 + min(3 * items, 20):
        return "ready"
    if elapsed >= 5:
        return "preparing"
    return "received"


class Kitchen:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    def send(self, order_id: str, user_id: str, guest: str, table: str, items: dict, total: float,
             ready_in: int) -> dict:
        now = time.time()
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO tickets VALUES (?, ?, ?, ?, ?, ?, 'received', ?, ?, ?)",
                (order_id, user_id, guest, table, json.dumps(items), total, now, now, ready_in),
            )
            self._db.commit()
        return self.ticket(order_id)

    def _row(self, r: sqlite3.Row, now: float) -> dict:
        t = {
            "order_id": r["order_id"],
            "user_id": r["user_id"],
            "guest": r["guest"],
            "table": r["table_no"],
            "items": json.loads(r["items"]),
            "total": r["total"],
            "status": r["status"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
            "ready_in_minutes": r["ready_in"],
        }
        if _auto() and t["status"] in ("received", "preparing"):
            auto = _auto_status(t, now)
            if STATUSES.index(auto) > STATUSES.index(t["status"]):
                t["status"] = auto
        t["age_seconds"] = int(now - t["created_at"])
        return t

    def ticket(self, order_id: str) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM tickets WHERE order_id = ?", (order_id,)).fetchone()
        return self._row(r, time.time()) if r else None

    def tickets(self, include_served_for: int = 600) -> list[dict]:
        """Open tickets, oldest first, plus those served in the last few minutes."""
        now = time.time()
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM tickets WHERE status != 'served' OR updated_at > ? ORDER BY created_at",
                (now - include_served_for,),
            ).fetchall()
        return [self._row(r, now) for r in rows]

    def set_status(self, order_id: str, status: str) -> dict | None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        with self._lock:
            cur = self._db.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE order_id = ?",
                (status, time.time(), order_id),
            )
            self._db.commit()
        return self.ticket(order_id) if cur.rowcount else None


_kitchen: Kitchen | None = None
_kitchen_lock = threading.Lock()


def get_kitchen() -> Kitchen:
    global _kitchen
    with _kitchen_lock:
        path = os.getenv("CAFE_DB_PATH") or str(Path(tempfile.gettempdir()) / "corner_cafe.db")
        if _kitchen is None or _kitchen.path != path:
            _kitchen = Kitchen(path)
        return _kitchen

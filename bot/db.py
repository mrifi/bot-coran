from __future__ import annotations

import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    start_ayah INTEGER NOT NULL,
    end_ayah INTEGER NOT NULL,
    angle TEXT,
    hook TEXT,
    question TEXT,
    sent_at TEXT NOT NULL,
    read_at TEXT,
    followup_sent INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS seen (
    kind TEXT NOT NULL,
    item TEXT NOT NULL,
    ts TEXT NOT NULL,
    PRIMARY KEY (kind, item)
);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL
);
"""


class DB:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- key/value ----
    def get(self, k: str, default=None):
        row = self.conn.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return row["v"] if row else default

    def get_int(self, k: str, default: int = 0) -> int:
        v = self.get(k)
        return int(v) if v is not None else default

    def set(self, k: str, v) -> None:
        self.conn.execute(
            "INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
            (k, str(v)),
        )
        self.conn.commit()

    # ---- deliveries ----
    def add_delivery(self, day, kind, start, end, angle, hook, question, now: datetime) -> int:
        cur = self.conn.execute(
            "INSERT INTO deliveries(day, kind, start_ayah, end_ayah, angle, hook, question, sent_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (day, kind, start, end, angle, hook, question, now.isoformat()),
        )
        self.conn.commit()
        return cur.lastrowid

    def delivery(self, delivery_id: int):
        return self.conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()

    def daily_for_day(self, day: str):
        return self.conn.execute(
            "SELECT * FROM deliveries WHERE day=? AND kind='daily' ORDER BY id DESC LIMIT 1", (day,)
        ).fetchone()

    def mark_read(self, delivery_id: int, now: datetime) -> None:
        self.conn.execute("UPDATE deliveries SET read_at=? WHERE id=?", (now.isoformat(), delivery_id))
        self.conn.commit()

    def mark_followup(self, delivery_id: int) -> None:
        self.conn.execute("UPDATE deliveries SET followup_sent=1 WHERE id=?", (delivery_id,))
        self.conn.commit()

    def recent_angles(self, n: int = 4) -> list[str]:
        rows = self.conn.execute(
            "SELECT angle FROM deliveries WHERE angle IS NOT NULL ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()
        return [r["angle"] for r in rows]

    def recent_hooks(self, n: int = 6) -> list[str]:
        rows = self.conn.execute(
            "SELECT hook FROM deliveries WHERE hook IS NOT NULL ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()
        return [r["hook"] for r in rows]

    def unread_streak(self) -> int:
        """Días seguidos (los más recientes) con la porción diaria sin leer."""
        rows = self.conn.execute(
            "SELECT read_at FROM deliveries WHERE kind='daily' ORDER BY id DESC LIMIT 30"
        ).fetchall()
        n = 0
        for r in rows:
            if r["read_at"]:
                break
            n += 1
        return n

    # ---- vistos (para no repetir hadices/duas) ----
    def add_seen(self, kind: str, item: str, now: datetime) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO seen(kind, item, ts) VALUES(?,?,?)", (kind, str(item), now.isoformat())
        )
        self.conn.commit()

    def seen(self, kind: str) -> set[str]:
        rows = self.conn.execute("SELECT item FROM seen WHERE kind=?", (kind,)).fetchall()
        return {r["item"] for r in rows}

    def last_with_question(self):
        return self.conn.execute(
            "SELECT * FROM deliveries WHERE question IS NOT NULL AND question != '' ORDER BY id DESC LIMIT 1"
        ).fetchone()

    # ---- conversación ----
    def add_chat(self, role: str, text: str, now: datetime) -> None:
        self.conn.execute("INSERT INTO chat(ts, role, text) VALUES(?,?,?)", (now.isoformat(), role, text))
        self.conn.commit()

    def recent_chat(self, n: int = 6) -> list[str]:
        rows = self.conn.execute("SELECT role, text FROM chat ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [f"{'Él' if r['role'] == 'user' else 'Tú'}: {r['text']}" for r in reversed(rows)]

    # ---- notes ----
    def add_note(self, kind: str, text: str, now: datetime) -> None:
        self.conn.execute(
            "INSERT INTO notes(ts, kind, text) VALUES(?,?,?)", (now.isoformat(), kind, text.strip())
        )
        self.conn.commit()

    def recent_notes(self, kind: str, n: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT ts, text FROM notes WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, n)
        ).fetchall()
        return [f"[{r['ts'][:10]}] {r['text']}" for r in reversed(rows)]

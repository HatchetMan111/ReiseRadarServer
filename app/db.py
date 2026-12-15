"""SQLite: Scans, Angebote (mit Score), Notification-Audit."""
import json
import sqlite3
import threading
from pathlib import Path

from .scoring import median_price

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    trigger TEXT NOT NULL,
    status TEXT NOT NULL,
    stats_json TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL REFERENCES scans(id),
    seen_at TEXT NOT NULL,
    offer_key TEXT NOT NULL,
    source TEXT NOT NULL,
    destination TEXT NOT NULL,
    hotel TEXT NOT NULL,
    url TEXT DEFAULT '',
    nightly_price REAL NOT NULL,
    total_price REAL,
    currency TEXT DEFAULT 'EUR',
    rating REAL,
    stars REAL,
    free_cancellation INTEGER DEFAULT 0,
    checkin TEXT DEFAULT '',
    checkout TEXT DEFAULT '',
    price_basis TEXT DEFAULT 'per_night',
    baseline_price REAL,
    baseline_samples INTEGER DEFAULT 0,
    discount_pct REAL,
    score REAL DEFAULT 0,
    raw_json TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_offers_scan ON offers(scan_id, score DESC);
CREATE INDEX IF NOT EXISTS idx_offers_dest ON offers(destination, seen_at);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_key TEXT NOT NULL,
    day TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    UNIQUE(offer_key, day)
);
"""


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        conn = self._connect()
        conn.executescript(SCHEMA)
        conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def start_scan(self, started_at: str, trigger: str) -> int:
        with self._lock, self._connect() as c:
            cur = c.execute(
                "INSERT INTO scans(started_at, trigger, status) VALUES (?, ?, 'running')",
                (started_at, trigger))
            c.commit()
            return int(cur.lastrowid)

    def finish_scan(self, scan_id: int, finished_at: str, status: str, stats: dict) -> None:
        with self._lock, self._connect() as c:
            c.execute("UPDATE scans SET finished_at=?, status=?, stats_json=? WHERE id=?",
                      (finished_at, status, json.dumps(stats, ensure_ascii=False), scan_id))
            c.commit()

    def baseline(self, destination: str, since_iso: str) -> tuple[float | None, int]:
        with self._connect() as c:
            rows = c.execute(
                "SELECT nightly_price FROM offers WHERE destination=? AND seen_at>=? ORDER BY seen_at DESC LIMIT 200",
                (destination, since_iso)).fetchall()
        prices = [r["nightly_price"] for r in rows]
        return median_price(prices), len(prices)

    def insert_offers(self, scan_id: int, seen_at: str, offers: list[dict]) -> int:
        with self._lock, self._connect() as c:
            c.executemany(
                """INSERT INTO offers(scan_id, seen_at, offer_key, source, destination, hotel, url,
                   nightly_price, total_price, currency, rating, stars, free_cancellation, checkin,
                   checkout, price_basis, baseline_price, baseline_samples, discount_pct, score, raw_json)
                   VALUES (:scan_id,:seen_at,:offer_key,:source,:destination,:hotel,:url,:nightly_price,
                   :total_price,:currency,:rating,:stars,:free_cancellation,:checkin,:checkout,:price_basis,
                   :baseline_price,:baseline_samples,:discount_pct,:score,:raw_json)""",
                offers)
            c.commit()
        return len(offers)

    def latest_scan_id(self) -> int | None:
        with self._connect() as c:
            r = c.execute("SELECT MAX(id) AS id FROM scans WHERE status='done'").fetchone()
        return r["id"] if r and r["id"] else None

    def last_scan(self) -> dict | None:
        with self._connect() as c:
            r = c.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["stats"] = json.loads(d.pop("stats_json") or "{}")
        except Exception:
            d["stats"] = {}
        return d

    def top_deals(self, scan_id: int | None, limit: int = 10) -> list[dict]:
        if scan_id is None:
            return []
        with self._connect() as c:
            rows = c.execute(
                "SELECT * FROM offers WHERE scan_id=? ORDER BY score DESC, nightly_price ASC LIMIT ?",
                (scan_id, limit)).fetchall()
        return [self._row(r) for r in rows]

    def recent_offers(self, limit: int = 50, destination: str = "") -> list[dict]:
        q = "SELECT * FROM offers"
        args: list = []
        if destination:
            q += " WHERE destination=?"
            args.append(destination)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._connect() as c:
            rows = c.execute(q, args).fetchall()
        return [self._row(r) for r in rows]

    def counts(self) -> dict:
        with self._connect() as c:
            scans = c.execute("SELECT COUNT(*) AS n FROM scans").fetchone()["n"]
            offers = c.execute("SELECT COUNT(*) AS n FROM offers").fetchone()["n"]
            dests = c.execute("SELECT COUNT(DISTINCT destination) AS n FROM offers").fetchone()["n"]
        return {"scans": scans, "offers_total": offers, "destinations_seen": dests}

    def mark_notified(self, offer_key: str, day: str, sent_at: str) -> bool:
        with self._lock, self._connect() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO notifications(offer_key, day, sent_at) VALUES (?, ?, ?)",
                (offer_key, day, sent_at))
            c.commit()
            return cur.rowcount > 0

    def was_notified(self, offer_key: str, day: str) -> bool:
        with self._connect() as c:
            r = c.execute("SELECT 1 FROM notifications WHERE offer_key=? AND day=?",
                          (offer_key, day)).fetchone()
        return r is not None

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["free_cancellation"] = bool(d.get("free_cancellation"))
        d.pop("raw_json", None)
        return d

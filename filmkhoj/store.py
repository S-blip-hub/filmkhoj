"""Accounts, lists, ratings and orders in SQLite."""
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'viewer' CHECK (role IN ('viewer', 'admin')),
  plan TEXT NOT NULL DEFAULT 'free', plan_paid INTEGER NOT NULL DEFAULT 0, plan_started TEXT, plan_ends TEXT);
CREATE TABLE IF NOT EXISTS lists (
  user INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, kind TEXT NOT NULL CHECK (kind IN ('later', 'favourite', 'history')),
  film INTEGER NOT NULL, at TEXT NOT NULL, PRIMARY KEY (user, kind, film));
CREATE TABLE IF NOT EXISTS ratings (
  user INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, film INTEGER NOT NULL,
  stars INTEGER NOT NULL CHECK (stars BETWEEN 1 AND 5), PRIMARY KEY (user, film));
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY, user INTEGER NOT NULL REFERENCES users ON DELETE CASCADE, plan TEXT NOT NULL, period TEXT NOT NULL,
  amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'created', payment TEXT, at TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def run(self, sql: str, *values) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, values).fetchall()]

    def one(self, sql: str, *values) -> dict | None:
        rows = self.run(sql, *values)
        return rows[0] if rows else None

    # Accounts

    def add_user(self, name: str, email: str, password: str, role: str = "viewer") -> dict:
        return self.one("INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?) RETURNING *", name, email.lower(), password, role)

    def user(self, uid: int) -> dict | None:
        return self.one("SELECT * FROM users WHERE id = ?", uid)

    def user_by_email(self, email: str) -> dict | None:
        return self.one("SELECT * FROM users WHERE email = ?", email.lower())

    def set_plan(self, uid: int, plan: str, paid: int = 0, started: str | None = None, ends: str | None = None) -> None:
        self.run("UPDATE users SET plan = ?, plan_paid = ?, plan_started = ?, plan_ends = ? WHERE id = ?", plan, paid, started, ends, uid)

    # Lists and ratings

    def put(self, uid: int, kind: str, film: int) -> None:
        self.run("INSERT INTO lists VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET at = excluded.at", uid, kind, film, now())

    def take(self, uid: int, kind: str, film: int) -> None:
        self.run("DELETE FROM lists WHERE user = ? AND kind = ? AND film = ?", uid, kind, film)

    def listed(self, uid: int, kind: str) -> list[int]:
        return [r["film"] for r in self.run("SELECT film FROM lists WHERE user = ? AND kind = ? ORDER BY at DESC", uid, kind)]

    def rate(self, uid: int, film: int, stars: int) -> dict:
        self.run("INSERT INTO ratings VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET stars = excluded.stars", uid, film, stars)
        return self.rating(film)

    def rating(self, film: int) -> dict:
        return self.one("SELECT ROUND(AVG(stars), 1) AS average, COUNT(*) AS votes FROM ratings WHERE film = ?", film)

    # Orders

    def add_order(self, order: str, uid: int, plan: str, period: str, amount: int) -> None:
        self.run("INSERT INTO orders (id, user, plan, period, amount, at) VALUES (?, ?, ?, ?, ?, ?)", order, uid, plan, period, amount, now())

    def order(self, order: str) -> dict | None:
        return self.one("SELECT * FROM orders WHERE id = ?", order)

    def pay_order(self, order: str, payment: str) -> bool:
        """True only the first time, so one payment cannot activate a plan twice."""
        return bool(self.run("UPDATE orders SET status = 'paid', payment = ? WHERE id = ? AND status = 'created' RETURNING id", payment, order))

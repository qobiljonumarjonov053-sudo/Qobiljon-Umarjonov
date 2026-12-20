"""Gaminga — ballar va reyting uchun SQLite baza."""
import sqlite3
import time
from pathlib import Path

START_DIAMONDS = 50     # yangi o'yinchiga sovg'a
DAILY_BONUS = 20        # /bonus — har 24 soatda

DB_PATH = Path(__file__).with_name("gaminga.db")


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    with _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS players (
                user_id INTEGER PRIMARY KEY,
                name    TEXT NOT NULL,
                points  INTEGER NOT NULL DEFAULT 0,
                wins    INTEGER NOT NULL DEFAULT 0,
                games   INTEGER NOT NULL DEFAULT 0
            )"""
        )
        cols = {r["name"] for r in c.execute("PRAGMA table_info(players)")}
        if "diamonds" not in cols:
            c.execute(f"ALTER TABLE players ADD COLUMN diamonds INTEGER NOT NULL DEFAULT {START_DIAMONDS}")
        if "last_bonus" not in cols:
            c.execute("ALTER TABLE players ADD COLUMN last_bonus REAL NOT NULL DEFAULT 0")


def record(user_id: int, name: str, points: int, won: bool) -> int:
    """O'yin natijasini yozadi va o'yinchining jami ballini qaytaradi."""
    with _conn() as c:
        c.execute(
            """INSERT INTO players (user_id, name, points, wins, games)
               VALUES (?, ?, ?, ?, 1)
               ON CONFLICT(user_id) DO UPDATE SET
                 name = excluded.name,
                 points = points + excluded.points,
                 wins = wins + excluded.wins,
                 games = games + 1""",
            (user_id, name, points, int(won)),
        )
        row = c.execute("SELECT points FROM players WHERE user_id = ?", (user_id,)).fetchone()
        return row["points"]


def profile(user_id: int):
    with _conn() as c:
        row = c.execute("SELECT * FROM players WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        rank = c.execute(
            "SELECT COUNT(*) + 1 FROM players WHERE points > ?", (row["points"],)
        ).fetchone()[0]
        return dict(row) | {"rank": rank}


def top(limit: int = 10):
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT name, points, wins, diamonds FROM players ORDER BY points DESC, wins DESC LIMIT ?",
            (limit,),
        )]


def ensure(user_id: int, name: str) -> None:
    """O'yinchi bazada bo'lmasa, boshlang'ich olmoslar bilan yaratadi."""
    with _conn() as c:
        c.execute(
            "INSERT INTO players (user_id, name, games) VALUES (?, ?, 0) "
            "ON CONFLICT(user_id) DO UPDATE SET name = excluded.name",
            (user_id, name),
        )


def diamonds(user_id: int) -> int:
    with _conn() as c:
        row = c.execute("SELECT diamonds FROM players WHERE user_id = ?", (user_id,)).fetchone()
        return row["diamonds"] if row else START_DIAMONDS


def add_diamonds(user_id: int, amount: int) -> int:
    with _conn() as c:
        c.execute("UPDATE players SET diamonds = diamonds + ? WHERE user_id = ?", (amount, user_id))
        return c.execute("SELECT diamonds FROM players WHERE user_id = ?", (user_id,)).fetchone()["diamonds"]


def take_stake(user_ids: list[int], amount: int) -> bool:
    """Hammadan bir vaqtda tikish oladi. Kimdadir yetmasa, hech kimdan olinmaydi."""
    with _conn() as c:
        for uid in user_ids:
            row = c.execute("SELECT diamonds FROM players WHERE user_id = ?", (uid,)).fetchone()
            if row is None or row["diamonds"] < amount:
                return False
        for uid in user_ids:
            c.execute("UPDATE players SET diamonds = diamonds - ? WHERE user_id = ?", (amount, uid))
        return True


def claim_bonus(user_id: int) -> tuple[bool, int]:
    """(olindimi, olmoslar yoki keyingi bonusgacha qolgan soniyalar)."""
    now = time.time()
    with _conn() as c:
        row = c.execute("SELECT last_bonus FROM players WHERE user_id = ?", (user_id,)).fetchone()
        wait = int(row["last_bonus"] + 86400 - now)
        if wait > 0:
            return False, wait
        c.execute(
            "UPDATE players SET diamonds = diamonds + ?, last_bonus = ? WHERE user_id = ?",
            (DAILY_BONUS, now, user_id),
        )
        return True, c.execute("SELECT diamonds FROM players WHERE user_id = ?", (user_id,)).fetchone()["diamonds"]

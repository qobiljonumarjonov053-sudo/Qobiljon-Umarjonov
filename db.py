"""Gaminga — ballar va reyting uchun SQLite baza."""
import sqlite3
from pathlib import Path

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
            "SELECT name, points, wins FROM players ORDER BY points DESC, wins DESC LIMIT ?",
            (limit,),
        )]

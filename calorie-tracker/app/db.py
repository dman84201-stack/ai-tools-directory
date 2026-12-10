"""SQLite-opslag voor maaltijden, onderdelen en dagdoelen."""

from __future__ import annotations

import datetime as dt
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .schemas import DayTotals, Goals, Item, Meal, MealIn, Totals

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "calorieen.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    date         TEXT NOT NULL,              -- YYYY-MM-DD
    meal_type    TEXT NOT NULL,
    description  TEXT NOT NULL,
    assumptions  TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_meals_date ON meals(date);

CREATE TABLE IF NOT EXISTS meal_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    meal_id    INTEGER NOT NULL REFERENCES meals(id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    name       TEXT NOT NULL,
    portion    TEXT NOT NULL DEFAULT '',
    kcal       REAL NOT NULL,
    protein_g  REAL NOT NULL,
    carbs_g    REAL NOT NULL,
    fat_g      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_meal ON meal_items(meal_id);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

MEAL_ORDER = {"ontbijt": 0, "lunch": 1, "avondeten": 2, "snack": 3}


def db_path() -> Path:
    return Path(os.getenv("CALORIE_DB", str(DEFAULT_DB)))


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


# ----------------------------------------------------------------- maaltijden
def _items_for(conn: sqlite3.Connection, meal_ids: list[int]) -> dict[int, list[Item]]:
    out: dict[int, list[Item]] = {mid: [] for mid in meal_ids}
    if not meal_ids:
        return out
    q = ",".join("?" * len(meal_ids))
    rows = conn.execute(
        f"SELECT * FROM meal_items WHERE meal_id IN ({q}) ORDER BY meal_id, position", meal_ids
    ).fetchall()
    for r in rows:
        out[r["meal_id"]].append(
            Item(
                name=r["name"], portion=r["portion"], kcal=r["kcal"],
                protein_g=r["protein_g"], carbs_g=r["carbs_g"], fat_g=r["fat_g"],
            )
        )
    return out


def _to_meal(row: sqlite3.Row, items: list[Item]) -> Meal:
    return Meal(
        id=row["id"],
        date=dt.date.fromisoformat(row["date"]),
        meal_type=row["meal_type"],
        description=row["description"],
        assumptions=row["assumptions"],
        created_at=row["created_at"],
        items=items,
        totals=Totals.from_items(items),
    )


def _insert_items(conn: sqlite3.Connection, meal_id: int, items: list[Item]) -> None:
    conn.executemany(
        "INSERT INTO meal_items (meal_id, position, name, portion, kcal, protein_g, carbs_g, fat_g)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (meal_id, i, it.name, it.portion, it.kcal, it.protein_g, it.carbs_g, it.fat_g)
            for i, it in enumerate(items)
        ],
    )


def create_meal(meal: MealIn) -> Meal:
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO meals (date, meal_type, description, assumptions) VALUES (?, ?, ?, ?)",
            (meal.date.isoformat(), meal.meal_type.value, meal.description.strip(), meal.assumptions.strip()),
        )
        meal_id = cur.lastrowid
        _insert_items(conn, meal_id, meal.items)
    return get_meal(meal_id)  # type: ignore[return-value]


def get_meal(meal_id: int) -> Meal | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM meals WHERE id = ?", (meal_id,)).fetchone()
        if row is None:
            return None
        return _to_meal(row, _items_for(conn, [meal_id])[meal_id])


def update_meal(meal_id: int, meal: MealIn) -> Meal | None:
    with connect() as conn:
        cur = conn.execute(
            "UPDATE meals SET date = ?, meal_type = ?, description = ?, assumptions = ? WHERE id = ?",
            (meal.date.isoformat(), meal.meal_type.value, meal.description.strip(),
             meal.assumptions.strip(), meal_id),
        )
        if cur.rowcount == 0:
            return None
        conn.execute("DELETE FROM meal_items WHERE meal_id = ?", (meal_id,))
        _insert_items(conn, meal_id, meal.items)
    return get_meal(meal_id)


def delete_meal(meal_id: int) -> bool:
    with connect() as conn:
        cur = conn.execute("DELETE FROM meals WHERE id = ?", (meal_id,))
        return cur.rowcount > 0


def meals_on(date: dt.date) -> list[Meal]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM meals WHERE date = ? ORDER BY id", (date.isoformat(),)
        ).fetchall()
        items = _items_for(conn, [r["id"] for r in rows])
        meals = [_to_meal(r, items[r["id"]]) for r in rows]
    meals.sort(key=lambda m: (MEAL_ORDER.get(m.meal_type.value, 9), m.id))
    return meals


def day_totals(start: dt.date, end: dt.date) -> list[DayTotals]:
    """Totalen per dag voor elke dag van start t/m end (ook dagen zonder maaltijden)."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT m.date AS date,
                   COUNT(DISTINCT m.id)          AS meal_count,
                   COALESCE(SUM(i.kcal), 0)      AS kcal,
                   COALESCE(SUM(i.protein_g), 0) AS protein_g,
                   COALESCE(SUM(i.carbs_g), 0)   AS carbs_g,
                   COALESCE(SUM(i.fat_g), 0)     AS fat_g
            FROM meals m LEFT JOIN meal_items i ON i.meal_id = m.id
            WHERE m.date BETWEEN ? AND ?
            GROUP BY m.date
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchall()
    by_date = {r["date"]: r for r in rows}
    out: list[DayTotals] = []
    d = start
    while d <= end:
        r = by_date.get(d.isoformat())
        out.append(
            DayTotals(
                date=d,
                meal_count=r["meal_count"] if r else 0,
                kcal=round(r["kcal"], 1) if r else 0,
                protein_g=round(r["protein_g"], 1) if r else 0,
                carbs_g=round(r["carbs_g"], 1) if r else 0,
                fat_g=round(r["fat_g"], 1) if r else 0,
            )
        )
        d += dt.timedelta(days=1)
    return out


# ----------------------------------------------------------------- doelen
GOAL_KEYS = ("kcal", "protein_g", "carbs_g", "fat_g")


def get_goals() -> Goals:
    with connect() as conn:
        rows = conn.execute(
            f"SELECT key, value FROM settings WHERE key IN ({','.join('?' * len(GOAL_KEYS))})",
            [f"goal_{k}" for k in GOAL_KEYS],
        ).fetchall()
    stored = {r["key"].removeprefix("goal_"): float(r["value"]) for r in rows}
    return Goals(**stored)


def set_goals(goals: Goals) -> Goals:
    with connect() as conn:
        conn.executemany(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [(f"goal_{k}", str(getattr(goals, k))) for k in GOAL_KEYS],
        )
    return get_goals()

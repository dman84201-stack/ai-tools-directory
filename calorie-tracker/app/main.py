"""FastAPI-app: API-routes + statische frontend."""

from __future__ import annotations

import datetime as dt
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")  # vóór de andere imports die env lezen

from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

from . import db  # noqa: E402
from .ai import EstimationError, estimate_meal  # noqa: E402
from .schemas import (  # noqa: E402
    DayOverview, Estimate, EstimateRequest, Goals, Meal, MealIn, Totals, WeekOverview,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Calorieën-tracker", lifespan=lifespan)
STATIC_DIR = BASE_DIR / "static"


# ----------------------------------------------------------------- foutafhandeling
@app.exception_handler(EstimationError)
async def _estimation_error(_, exc: EstimationError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


FIELD_NL = {
    "description": "beschrijving", "meal_type": "type maaltijd", "date": "datum",
    "items": "onderdelen", "name": "naam", "kcal": "kcal", "protein_g": "eiwit",
    "carbs_g": "koolhydraten", "fat_g": "vet", "portion": "portie",
}


@app.exception_handler(RequestValidationError)
async def _validation_error(_, exc: RequestValidationError):
    msgs = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query")]
        label = " → ".join(FIELD_NL.get(p, f"#{int(p) + 1}" if p.isdigit() else p) for p in loc)
        msgs.append(f"{label}: {_nl_error(err)}" if label else _nl_error(err))
    return JSONResponse(status_code=422, content={"detail": "Ongeldige invoer – " + "; ".join(msgs)})


def _nl_error(err: dict) -> str:
    t = err.get("type", "")
    ctx = err.get("ctx") or {}
    if t == "missing":
        return "verplicht"
    if t == "greater_than_equal":
        return f"moet ≥ {ctx.get('ge')} zijn"
    if t == "greater_than":
        return f"moet > {ctx.get('gt')} zijn"
    if t == "less_than_equal":
        return f"moet ≤ {ctx.get('le')} zijn"
    if t == "string_too_short":
        return "is te kort of leeg"
    if t == "too_short":
        return "minstens één onderdeel nodig"
    if t == "enum":
        return "ongeldige keuze"
    if t.startswith("float") or t.startswith("int"):
        return "moet een getal zijn"
    if t.startswith("date"):
        return "ongeldige datum"
    return err.get("msg", "ongeldig")


# ----------------------------------------------------------------- AI
@app.post("/api/estimate", response_model=Estimate)
async def api_estimate(req: EstimateRequest) -> Estimate:
    """Laat de AI een maaltijd schatten. Wordt NIET opgeslagen."""
    return await run_in_threadpool(estimate_meal, req.description, req.meal_type)


# ----------------------------------------------------------------- maaltijden
@app.post("/api/meals", response_model=Meal, status_code=201)
def api_create_meal(meal: MealIn) -> Meal:
    return db.create_meal(meal)


@app.get("/api/meals/{meal_id}", response_model=Meal)
def api_get_meal(meal_id: int) -> Meal:
    meal = db.get_meal(meal_id)
    if meal is None:
        raise HTTPException(404, "Maaltijd niet gevonden.")
    return meal


@app.put("/api/meals/{meal_id}", response_model=Meal)
def api_update_meal(meal_id: int, meal: MealIn) -> Meal:
    updated = db.update_meal(meal_id, meal)
    if updated is None:
        raise HTTPException(404, "Maaltijd niet gevonden.")
    return updated


@app.delete("/api/meals/{meal_id}", status_code=204)
def api_delete_meal(meal_id: int) -> None:
    if not db.delete_meal(meal_id):
        raise HTTPException(404, "Maaltijd niet gevonden.")


# ----------------------------------------------------------------- overzichten
@app.get("/api/day", response_model=DayOverview)
def api_day(date: dt.date | None = Query(default=None)) -> DayOverview:
    date = date or dt.date.today()
    meals = db.meals_on(date)
    all_items = [i for m in meals for i in m.items]
    return DayOverview(date=date, meals=meals, totals=Totals.from_items(all_items), goals=db.get_goals())


@app.get("/api/week", response_model=WeekOverview)
def api_week(end: dt.date | None = Query(default=None)) -> WeekOverview:
    """Zeven dagen t/m `end` (standaard vandaag)."""
    end = end or dt.date.today()
    start = end - dt.timedelta(days=6)
    days = db.day_totals(start, end)
    logged = [d.kcal for d in days if d.meal_count > 0]
    avg = round(sum(logged) / len(logged), 0) if logged else 0
    return WeekOverview(start=start, end=end, days=days, average_kcal=avg, goals=db.get_goals())


@app.get("/api/goals", response_model=Goals)
def api_get_goals() -> Goals:
    return db.get_goals()


@app.put("/api/goals", response_model=Goals)
def api_set_goals(goals: Goals) -> Goals:
    return db.set_goals(goals)


# ----------------------------------------------------------------- frontend
@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

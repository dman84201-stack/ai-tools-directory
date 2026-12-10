"""Pydantic-modellen voor de API en voor het gestructureerde AI-antwoord."""

from __future__ import annotations

import datetime as dt
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class MealType(str, Enum):
    ontbijt = "ontbijt"
    lunch = "lunch"
    avondeten = "avondeten"
    snack = "snack"


# --------------------------------------------------------------------------
# Schema dat het model MOET teruggeven (structured outputs).
# Bewust zonder min/max-constraints: die controleren we zelf in ai.py,
# zodat we een duidelijke Nederlandse foutmelding kunnen geven.
# --------------------------------------------------------------------------
class AIItem(BaseModel):
    naam: str = Field(description="Naam van het onderdeel, bijv. 'Volkoren brood'")
    portie: str = Field(
        description="Aangenomen portiegrootte, concreet met gewicht of volume, "
        "bijv. '2 sneetjes (70 g)' of '1 glas halfvolle melk (200 ml)'"
    )
    kcal: float = Field(description="Geschatte energie in kcal")
    eiwit_g: float = Field(description="Eiwitten in gram")
    koolhydraten_g: float = Field(description="Koolhydraten in gram")
    vet_g: float = Field(description="Vetten in gram")


class AIMealEstimate(BaseModel):
    onderdelen: list[AIItem] = Field(description="Elk afzonderlijk onderdeel van de maaltijd")
    aannames: str = Field(
        description="Korte toelichting (1-3 zinnen, Nederlands) op de aangenomen "
        "portiegroottes en bereiding waarop de schatting is gebaseerd"
    )


# --------------------------------------------------------------------------
# API-modellen
# --------------------------------------------------------------------------
class Item(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    portion: str = Field(default="", max_length=300)
    kcal: float = Field(ge=0, le=20000)
    protein_g: float = Field(ge=0, le=2000)
    carbs_g: float = Field(ge=0, le=2000)
    fat_g: float = Field(ge=0, le=2000)

    @field_validator("name", "portion")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


class Totals(BaseModel):
    kcal: float = 0
    protein_g: float = 0
    carbs_g: float = 0
    fat_g: float = 0

    @classmethod
    def from_items(cls, items: list[Item]) -> "Totals":
        return cls(
            kcal=round(sum(i.kcal for i in items), 1),
            protein_g=round(sum(i.protein_g for i in items), 1),
            carbs_g=round(sum(i.carbs_g for i in items), 1),
            fat_g=round(sum(i.fat_g for i in items), 1),
        )


class EstimateRequest(BaseModel):
    description: str = Field(min_length=2, max_length=1000)
    meal_type: MealType


class Estimate(BaseModel):
    description: str
    meal_type: MealType
    assumptions: str
    items: list[Item]
    totals: Totals


class MealIn(BaseModel):
    date: dt.date
    meal_type: MealType
    description: str = Field(min_length=1, max_length=1000)
    assumptions: str = Field(default="", max_length=2000)
    items: list[Item] = Field(min_length=1, max_length=50)


class Meal(MealIn):
    id: int
    created_at: str
    totals: Totals


class DayOverview(BaseModel):
    date: dt.date
    meals: list[Meal]
    totals: Totals
    goals: "Goals"


class Goals(BaseModel):
    kcal: float = Field(default=2000, gt=0, le=20000)
    protein_g: float = Field(default=100, ge=0, le=2000)
    carbs_g: float = Field(default=250, ge=0, le=2000)
    fat_g: float = Field(default=70, ge=0, le=2000)


class DayTotals(Totals):
    date: dt.date
    meal_count: int = 0


class WeekOverview(BaseModel):
    start: dt.date
    end: dt.date
    days: list[DayTotals]
    average_kcal: float
    goals: Goals


DayOverview.model_rebuild()

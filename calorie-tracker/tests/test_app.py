"""Tests zonder echte API-calls: de Anthropic-client wordt vervangen door een stub.

Draai met:  pytest -q
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import ai, main
from app.ai import EstimationError, estimate_meal
from app.schemas import MealType


# ----------------------------------------------------------------- helpers
class StubClient:
    """Bootst client.beta.messages.create na en onthoudt de aanroep."""

    def __init__(self, text: str | None = None, stop_reason: str = "end_turn"):
        self.calls: list[dict] = []
        content = [] if text is None else [SimpleNamespace(type="text", text=text)]
        self._response = SimpleNamespace(content=content, stop_reason=stop_reason)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._response


GOOD = {
    "onderdelen": [
        {"naam": "Volkoren brood", "portie": "2 sneetjes (70 g)", "kcal": 168,
         "eiwit_g": 7.0, "koolhydraten_g": 28.0, "vet_g": 2.1},
        {"naam": "Jonge kaas 48+", "portie": "2 plakjes (40 g)", "kcal": 142,
         "eiwit_g": 9.2, "koolhydraten_g": 0.0, "vet_g": 11.6},
        {"naam": "Halfvolle melk", "portie": "1 glas (200 ml)", "kcal": 92,
         "eiwit_g": 7.0, "koolhydraten_g": 9.4, "vet_g": 3.0},
    ],
    "aannames": "Volkoren brood zonder boter, gewone plakjes kaas en een glas van 200 ml.",
}


# ----------------------------------------------------------------- AI-laag
def test_estimate_valid_response_and_request_shape():
    stub = StubClient(json.dumps(GOOD))
    est = estimate_meal("2 boterhammen met kaas en een glas melk", MealType.ontbijt, client=stub)

    assert [i.name for i in est.items] == ["Volkoren brood", "Jonge kaas 48+", "Halfvolle melk"]
    assert est.totals.kcal == 402
    assert est.totals.protein_g == 23.2
    assert "200 ml" in est.assumptions

    call = stub.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    schema = call["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"onderdelen", "aannames"}
    assert call["fallbacks"] == "default"
    assert "tool_choice" not in call
    assert "ontbijt" in call["messages"][0]["content"]


def test_invalid_json_gives_clear_error():
    with pytest.raises(EstimationError, match="geen geldige JSON"):
        estimate_meal("pasta", MealType.avondeten, client=StubClient("{niet: json"))


def test_wrong_schema_gives_clear_error():
    bad = json.dumps({"onderdelen": [{"naam": "x"}], "aannames": ""})
    with pytest.raises(EstimationError, match="verwachte schema"):
        estimate_meal("pasta", MealType.avondeten, client=StubClient(bad))


def test_negative_value_rejected():
    data = json.loads(json.dumps(GOOD))
    data["onderdelen"][0]["kcal"] = -5
    with pytest.raises(EstimationError, match="ongeldige waarde"):
        estimate_meal("brood", MealType.lunch, client=StubClient(json.dumps(data)))


def test_no_food_recognised():
    data = {"onderdelen": [], "aannames": "Dit is een zin over het weer."}
    with pytest.raises(EstimationError, match="Geen voedsel herkend") as e:
        estimate_meal("het regent", MealType.snack, client=StubClient(json.dumps(data)))
    assert e.value.status_code == 422


def test_refusal_and_truncation():
    with pytest.raises(EstimationError, match="niet verwerken"):
        estimate_meal("x x", MealType.snack, client=StubClient(None, stop_reason="refusal"))
    with pytest.raises(EstimationError, match="afgebroken"):
        estimate_meal("x x", MealType.snack, client=StubClient('{"onder', stop_reason="max_tokens"))


def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(EstimationError, match="ANTHROPIC_API_KEY") as e:
        estimate_meal("appel", MealType.snack)
    assert e.value.status_code == 503


# ----------------------------------------------------------------- API + opslag
@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CALORIE_DB", str(tmp_path / "test.db"))
    with TestClient(main.app) as c:
        yield c


def _meal(date="2026-12-10", meal_type="ontbijt", kcal=400):
    return {
        "date": date, "meal_type": meal_type, "description": "test", "assumptions": "",
        "items": [{"name": "Brood", "portion": "70 g", "kcal": kcal,
                   "protein_g": 10, "carbs_g": 50, "fat_g": 5}],
    }


def test_estimate_endpoint(client, monkeypatch):
    stub = StubClient(json.dumps(GOOD))
    monkeypatch.setattr(main, "estimate_meal",
                        lambda d, t: ai.estimate_meal(d, t, client=stub))
    r = client.post("/api/estimate", json={"description": "2 boterhammen", "meal_type": "lunch"})
    assert r.status_code == 200
    assert r.json()["totals"]["kcal"] == 402


def test_estimate_endpoint_error_is_json(client, monkeypatch):
    stub = StubClient("kapot")
    monkeypatch.setattr(main, "estimate_meal",
                        lambda d, t: ai.estimate_meal(d, t, client=stub))
    r = client.post("/api/estimate", json={"description": "2 boterhammen", "meal_type": "lunch"})
    assert r.status_code == 502
    assert "JSON" in r.json()["detail"]


def test_meal_crud_and_day_overview(client):
    r = client.post("/api/meals", json=_meal())
    assert r.status_code == 201
    meal = r.json()
    assert meal["totals"]["kcal"] == 400

    client.post("/api/meals", json=_meal(meal_type="snack", kcal=150))
    day = client.get("/api/day", params={"date": "2026-12-10"}).json()
    assert len(day["meals"]) == 2
    assert day["totals"]["kcal"] == 550
    assert day["goals"]["kcal"] == 2000

    upd = _meal(kcal=300)
    upd["items"].append({"name": "Kaas", "portion": "", "kcal": 80,
                         "protein_g": 5, "carbs_g": 0, "fat_g": 6})
    r = client.put(f"/api/meals/{meal['id']}", json=upd)
    assert r.status_code == 200 and r.json()["totals"]["kcal"] == 380

    assert client.delete(f"/api/meals/{meal['id']}").status_code == 204
    assert client.get(f"/api/meals/{meal['id']}").status_code == 404
    assert client.get("/api/day", params={"date": "2026-12-10"}).json()["totals"]["kcal"] == 150


def test_validation_errors_in_dutch(client):
    bad = _meal()
    bad["items"] = []
    r = client.post("/api/meals", json=bad)
    assert r.status_code == 422
    assert "onderdelen" in r.json()["detail"]

    bad = _meal(kcal=-1)
    r = client.post("/api/meals", json=bad)
    assert r.status_code == 422 and "kcal" in r.json()["detail"]


def test_week_and_goals(client):
    client.post("/api/meals", json=_meal(date="2026-12-08", kcal=1800))
    client.post("/api/meals", json=_meal(date="2026-12-10", kcal=2200))
    week = client.get("/api/week", params={"end": "2026-12-10"}).json()
    assert [d["date"] for d in week["days"]][0] == "2026-12-04"
    assert len(week["days"]) == 7
    assert week["days"][4]["kcal"] == 1800
    assert week["average_kcal"] == 2000

    r = client.put("/api/goals", json={"kcal": 1800, "protein_g": 120, "carbs_g": 200, "fat_g": 60})
    assert r.status_code == 200
    assert client.get("/api/goals").json()["protein_g"] == 120

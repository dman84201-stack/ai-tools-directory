"""Live-test van de AI-schatting met een paar voorbeeldmaaltijden.

Gebruik (vanuit de map calorie-tracker, met ANTHROPIC_API_KEY in .env):

    python scripts/test_ai.py
    python scripts/test_ai.py "een kom yoghurt met muesli en een banaan"

Dit doet echte API-calls (kost een paar cent).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.ai import EstimationError, estimate_meal  # noqa: E402
from app.schemas import MealType  # noqa: E402

VOORBEELDEN = [
    ("2 boterhammen met kaas en een glas melk", MealType.ontbijt),
    ("bord pasta bolognese, grote portie", MealType.avondeten),
    ("kopje koffie met melk en een stroopwafel", MealType.snack),
    ("broodje kroket en een blikje cola", MealType.lunch),
    ("het regent vandaag", MealType.snack),  # moet netjes 'Geen voedsel herkend' geven
]


def main() -> int:
    voorbeelden = [(" ".join(sys.argv[1:]), MealType.lunch)] if len(sys.argv) > 1 else VOORBEELDEN
    fouten = 0
    for tekst, soort in voorbeelden:
        print(f"\n=== [{soort.value}] {tekst}")
        t0 = time.time()
        try:
            est = estimate_meal(tekst, soort)
        except EstimationError as e:
            print(f"  ✗ ({e.status_code}) {e.message}")
            fouten += 1
            continue
        for i in est.items:
            print(f"  • {i.name:<28} {i.portion:<34} {i.kcal:>6.0f} kcal  "
                  f"E {i.protein_g:>5.1f}  K {i.carbs_g:>5.1f}  V {i.fat_g:>5.1f}")
        t = est.totals
        print(f"  = Totaal {t.kcal:.0f} kcal · E {t.protein_g:.1f} g · K {t.carbs_g:.1f} g · V {t.fat_g:.1f} g")
        print(f"  Aannames: {est.assumptions}")
        print(f"  ({time.time() - t0:.1f} s)")
    print(f"\nKlaar: {len(voorbeelden) - fouten} geslaagd, {fouten} met fout(melding).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

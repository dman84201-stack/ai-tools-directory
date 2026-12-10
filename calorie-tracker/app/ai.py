"""AI-schatting van calorieën en macro's via de Anthropic Claude API.

Het model moet antwoorden volgens een vast JSON-schema (structured outputs:
``output_config.format``). Daarna valideren we het antwoord nog eens met
Pydantic én met inhoudelijke controles, zodat de rest van de app altijd met
schone data werkt. Elke fout wordt omgezet in een ``EstimationError`` met een
duidelijke Nederlandse melding.
"""

from __future__ import annotations

import json
import logging
import os
from functools import lru_cache

import anthropic
from pydantic import ValidationError

from .schemas import AIMealEstimate, Estimate, Item, MealType, Totals

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-5"
# Bij een weigering door de veiligheidsfilters probeert de API het verzoek
# automatisch opnieuw op het standaard-fallbackmodel (server-side fallback).
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM_PROMPT = """\
Je bent een ervaren Nederlandse diëtist. De gebruiker beschrijft in gewone taal wat \
hij of zij gegeten of gedronken heeft. Schat de voedingswaarde zo realistisch mogelijk.

Werkwijze:
- Splits de maaltijd op in losse onderdelen (bijv. brood, kaas en melk apart). \
Beleg, sauzen, boter en dranken zijn aparte onderdelen als ze genoemd worden of \
vanzelfsprekend zijn (zoals boter op een boterham alleen als dat gebruikelijk is; \
noem het dan in de aannames).
- Gebruik genoemde hoeveelheden letterlijk. Ontbreekt een hoeveelheid, neem dan een \
gangbare Nederlandse portie (Voedingscentrum / NEVO-tabel als referentie). Woorden \
als "groot", "klein", "flink bord" of "halve" verwerk je in de portie.
- Geef bij elk onderdeel een concrete portie met gewicht of volume, bijv. \
"2 sneetjes volkoren brood (70 g)" of "1 glas halfvolle melk (200 ml)".
- kcal, eiwit_g, koolhydraten_g en vet_g zijn getallen per onderdeel voor de \
aangenomen portie (geen bereik). Rond kcal af op hele getallen, macro's op 1 decimaal.
- Controleer dat de kcal ongeveer klopt met de macro's \
(4 kcal/g eiwit en koolhydraten, 9 kcal/g vet, 7 kcal/g alcohol).
- "aannames": 1-3 korte zinnen in het Nederlands over de belangrijkste aannames \
(portiegroottes, bereiding, soort product).
- Beschrijft de tekst geen eten of drinken, geef dan een lege lijst "onderdelen" en \
leg in "aannames" kort uit waarom.

Alle tekst in je antwoord is Nederlands."""


class EstimationError(Exception):
    """Fout bij het schatten, met een melding die we aan de gebruiker kunnen tonen."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@lru_cache(maxsize=1)
def _default_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(timeout=90.0, max_retries=2)


def _ensure_api_key() -> None:
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise EstimationError(
            "Er is geen ANTHROPIC_API_KEY ingesteld. Zet je API-key in het bestand "
            ".env (zie .env.example) en herstart de server.",
            status_code=503,
        )


def _build_user_message(description: str, meal_type: MealType) -> str:
    return f"Type maaltijd: {meal_type.value}\nWat ik gegeten heb: {description.strip()}"


def _validate(ai: AIMealEstimate) -> list[Item]:
    """Inhoudelijke controle van het AI-antwoord; zet het om naar API-items."""
    if not ai.onderdelen:
        reden = ai.aannames.strip() or "De beschrijving lijkt geen eten of drinken te bevatten."
        raise EstimationError(f"Geen voedsel herkend. {reden}", status_code=422)

    items: list[Item] = []
    for o in ai.onderdelen:
        waarden = {
            "kcal": o.kcal,
            "eiwit": o.eiwit_g,
            "koolhydraten": o.koolhydraten_g,
            "vet": o.vet_g,
        }
        for label, v in waarden.items():
            if v != v or v < 0 or v > 10000:  # NaN, negatief of absurd groot
                raise EstimationError(
                    f"De AI gaf een ongeldige waarde voor {label} bij '{o.naam}' ({v}). "
                    "Probeer het opnieuw of vul de waarden handmatig in."
                )
        if not o.naam.strip():
            raise EstimationError("De AI gaf een onderdeel zonder naam terug. Probeer het opnieuw.")
        items.append(
            Item(
                name=o.naam.strip()[:200],
                portion=o.portie.strip()[:300],
                kcal=round(o.kcal),
                protein_g=round(o.eiwit_g, 1),
                carbs_g=round(o.koolhydraten_g, 1),
                fat_g=round(o.vet_g, 1),
            )
        )
    return items


def estimate_meal(
    description: str,
    meal_type: MealType,
    client: anthropic.Anthropic | None = None,
) -> Estimate:
    """Vraag Claude om een schatting en geef een gevalideerde ``Estimate`` terug."""
    if client is None:
        _ensure_api_key()
        client = _default_client()

    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": _build_user_message(description, meal_type)}],
            output_config={
                "effort": "medium",
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(AIMealEstimate),
                },
            },
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise EstimationError(
            "De API-key wordt geweigerd. Controleer ANTHROPIC_API_KEY in .env.", 503
        )
    except anthropic.PermissionDeniedError:
        raise EstimationError("Deze API-key heeft geen toegang tot het model.", 503)
    except anthropic.NotFoundError:
        raise EstimationError(f"Het model '{MODEL}' is niet gevonden voor deze API-key.", 503)
    except anthropic.RateLimitError:
        raise EstimationError("Te veel verzoeken naar de AI. Wacht even en probeer opnieuw.", 429)
    except anthropic.BadRequestError as e:
        log.error("BadRequest van Anthropic API: %s", e.message)
        raise EstimationError(f"De AI-aanvraag werd afgewezen: {e.message}", 502)
    except anthropic.APIStatusError as e:
        log.error("Anthropic API-fout %s: %s", e.status_code, e.message)
        if e.status_code >= 500:
            raise EstimationError("De AI-dienst is tijdelijk niet bereikbaar. Probeer het later opnieuw.", 503)
        raise EstimationError(f"Fout van de AI-dienst ({e.status_code}): {e.message}", 502)
    except anthropic.APITimeoutError:
        raise EstimationError("De AI reageerde niet op tijd. Probeer het opnieuw.", 504)
    except anthropic.APIConnectionError:
        raise EstimationError("Kan geen verbinding maken met de AI-dienst. Controleer je internet.", 503)

    if response.stop_reason == "refusal":
        raise EstimationError(
            "De AI wilde deze beschrijving niet verwerken. Formuleer het anders of vul handmatig in.",
            422,
        )
    if response.stop_reason == "max_tokens":
        raise EstimationError("Het AI-antwoord was te lang en werd afgebroken. Maak de beschrijving korter.")

    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise EstimationError("De AI gaf een leeg antwoord. Probeer het opnieuw.")

    try:
        ai = AIMealEstimate.model_validate_json(text)
    except ValidationError as e:
        log.error("Ongeldige JSON van AI: %s\n%s", e, text[:2000])
        try:
            json.loads(text)
            detail = "het antwoord paste niet in het verwachte schema"
        except json.JSONDecodeError:
            detail = "het antwoord was geen geldige JSON"
        raise EstimationError(f"De AI-schatting kon niet worden gelezen ({detail}). Probeer het opnieuw.")

    items = _validate(ai)
    return Estimate(
        description=description.strip(),
        meal_type=meal_type,
        assumptions=ai.aannames.strip(),
        items=items,
        totals=Totals.from_items(items),
    )

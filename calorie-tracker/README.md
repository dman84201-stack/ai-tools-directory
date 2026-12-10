# Calorieën-tracker

Een lokale webapp waarin je in gewone taal typt wat je gegeten hebt
(“2 boterhammen met kaas en een glas melk”). Claude schat per onderdeel de
kcal, eiwitten, koolhydraten en vetten, en vertelt welke portiegrootte hij
heeft aangenomen. Je controleert en past de schatting aan en slaat hem op.

- **Invoer**: vrije tekst + type maaltijd (ontbijt, lunch, avondeten, snack)
- **AI-schatting** per onderdeel én totaal, met de aangenomen portie
- **Aanpassen** vóór het opslaan (waarden wijzigen, onderdelen toevoegen/verwijderen,
  opnieuw schatten) en **bewerken/verwijderen** nadat het is opgeslagen
- **Dagoverzicht** met totalen en voortgangsbalken naar je **instelbare dagdoelen**
- **Weekgrafiek** (ma–zo) met kcal per dag en je doellijn; klik op een dag om erheen te gaan
- **Terugbladeren** naar eerdere dagen (pijltjes of datumkiezer), ook om achteraf iets toe te voegen
- Mobielvriendelijk, licht/donker thema, alles in het Nederlands

## Techniek

| Onderdeel | Keuze |
|---|---|
| Backend | Python 3.10+ · FastAPI |
| Opslag | SQLite (`data/calorieen.db`, wordt automatisch aangemaakt) |
| AI | Anthropic Python SDK · model `claude-sonnet-5-5` |
| Frontend | Eén HTML-pagina met vanilla JS/CSS (geen build-stap, geen CDN) |

### Hoe de AI-schatting betrouwbaar JSON oplevert

`app/ai.py` gebruikt **structured outputs** (`output_config.format` met een vast
JSON-schema, gegenereerd uit het Pydantic-model `AIMealEstimate`). De API
garandeert dat het antwoord aan dat schema voldoet. Daarna controleert de app
het antwoord nog eens zelf:

1. `stop_reason` (weigering of afgebroken antwoord → duidelijke melding)
2. Pydantic-validatie van de JSON (ongeldige JSON of verkeerd schema → melding)
3. Inhoudelijk: geen negatieve/absurde waarden, elk onderdeel heeft een naam,
   en “geen voedsel herkend” als de tekst geen eten beschrijft

Elke fout wordt een Nederlandse foutmelding in de interface. De totalen worden
door de app zelf opgeteld uit de onderdelen, zodat ze altijd kloppen, ook nadat
je iets hebt aangepast.

> Waarom geen “geforceerde” tool use? Bij `claude-sonnet-5-5` geeft de API een
> fout op `tool_choice: any/tool`. Structured outputs geeft dezelfde garantie
> (een vast schema) zonder die beperking.

Daarnaast staat **server-side fallback** aan (`fallbacks: "default"`): weigert
het model een verzoek door een veiligheidsfilter, dan probeert de API het
automatisch op een ander model. Wil je dat niet, haal dan `betas=` en
`fallbacks=` weg uit `estimate_meal` in `app/ai.py`.

## Installatie

Vereist: Python 3.10 of nieuwer.

```bash
cd calorie-tracker

# virtuele omgeving (aanbevolen)
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### API-key instellen

Maak een API-key aan in de [Claude Console](https://platform.claude.com/settings/keys)
en zet hem in een `.env`-bestand:

```bash
cp .env.example .env
# open .env en vul in:  ANTHROPIC_API_KEY=sk-ant-...
```

`.env` staat in `.gitignore` en wordt nooit gecommit. De key staat nergens in de code.

## Starten

```bash
uvicorn app.main:app --reload
```

Open daarna <http://127.0.0.1:8000> in je browser.

Op je telefoon gebruiken (zelfde wifi-netwerk):

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

en open `http://<ip-van-je-computer>:8000` op je telefoon. Let op: er is geen
inlog, dus doe dit alleen op een vertrouwd netwerk.

## Testen

**AI-call live testen** met een paar voorbeeldmaaltijden (doet echte API-calls,
kost een paar cent):

```bash
python scripts/test_ai.py
python scripts/test_ai.py "kom yoghurt met muesli en een banaan"
```

**Automatische tests** (zonder API-calls; de AI wordt vervangen door een stub):

```bash
pip install -r requirements-dev.txt
pytest -q
```

## API

De interface praat met deze endpoints (interactieve docs op `/docs`):

| Methode | Pad | Doel |
|---|---|---|
| `POST` | `/api/estimate` | AI-schatting voor `{description, meal_type}` (wordt niet opgeslagen) |
| `POST` | `/api/meals` | Maaltijd opslaan |
| `GET` / `PUT` / `DELETE` | `/api/meals/{id}` | Maaltijd ophalen / wijzigen / verwijderen |
| `GET` | `/api/day?date=JJJJ-MM-DD` | Maaltijden + totalen + doelen van een dag |
| `GET` | `/api/week?end=JJJJ-MM-DD` | Totalen per dag voor 7 dagen t/m `end` |
| `GET` / `PUT` | `/api/goals` | Dagdoelen (kcal, eiwit, koolhydraten, vet) |

## Projectstructuur

```
calorie-tracker/
├── app/
│   ├── ai.py        # Claude-aanroep, schema, validatie, foutmeldingen
│   ├── db.py        # SQLite-opslag
│   ├── main.py      # FastAPI-routes
│   └── schemas.py   # Pydantic-modellen
├── static/          # index.html, style.css, app.js
├── scripts/test_ai.py
├── tests/test_app.py
├── requirements.txt
└── .env.example
```

## Opmerkingen

- Schattingen zijn indicatief; controleer ze, vooral bij zelfgemaakte gerechten.
- De database is een gewoon bestand (`data/calorieen.db`); kopieer het om een
  back-up te maken. Een ander pad kies je met `CALORIE_DB` in `.env`.

## Artifact-versie (in de browser, zonder installatie)

`artifact/` bevat een versie die als Claude-artifact draait: één HTML-pagina
zonder server. Daarin:

- roept de pagina Claude aan via de `sample`-functie van het artifact, op het
  Claude-account van wie de pagina gebruikt (geen API-key nodig; de eerste keer
  vraagt Claude om toestemming);
- worden maaltijden en doelen privé per persoon opgeslagen in de database van
  het artifact (`db`), in plaats van in SQLite.

Bouwen na een wijziging: `python artifact/build.py` (voegt `static/style.css`,
`artifact/body.html` en `artifact/app.js` samen tot `artifact/index.html`).

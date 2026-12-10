"""Bouwt artifact/index.html uit static/style.css + artifact/body.html + artifact/app.js."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
css = (ROOT / "static/style.css").read_text()

# Donker thema: zowel via OS-instelling als via data-theme van de viewer.
m = re.search(r"@media \(prefers-color-scheme: dark\) \{\n  :root \{\n(.*?)\n  \}\n\}\n", css, re.S)
dark_vars = m.group(1)
css = css.replace(m.group(0),
    "@media (prefers-color-scheme: dark) {\n  :root:where(:not([data-theme=\"light\"])) {\n" + dark_vars + "\n  }\n}\n"
    ":root[data-theme=\"dark\"] {\n" + dark_vars + "\n}\n:root[data-theme=\"light\"] { color-scheme: light; }\n")
css += """
/* artifact-extra's */
* { min-width: 0; }
body { overflow-x: clip; }
.banner { margin: 0; padding: .75rem 1rem; border-radius: 12px; background: var(--accent-soft); font-size: .92rem; }
.btn.armed { color: var(--danger); }
claude-share { margin-left: .25rem; }
@media (prefers-reduced-motion: reduce) { .progress .fill { transition: none; } .spinner { animation-duration: 2s; } }
"""

header = """/* VOICE: rustig en praktisch, een hulpmiddel voor elke dag.
   IDEA: een voedingsdagboekje met een weegschaal-achtige weekbalk.
   PICTURE: het invoerveld en de AI-schatting zelf staan bovenaan.
   COLOUR and TYPE: wit/neutraal met één groen accent, blauwe datareeks; systeemlettertype.
   LAYOUT: één kolom tot 760px, kaarten onder elkaar, mobiel eerst. */
"""

body = (ROOT / "artifact/body.html").read_text()
js = (ROOT / "artifact/app.js").read_text()

html = f"""<!DOCTYPE html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Calorieën-tracker</title>
<meta name="claude:search" content="Een calorieën-tracker in het Nederlands: je typt in gewone taal wat je gegeten hebt en Claude schat kcal, eiwitten, koolhydraten en vetten per onderdeel, met de aangenomen portie. Je past de schatting aan en slaat hem op. Met dagoverzicht en voortgangsbalken naar dagdoelen, en een weekgrafiek van kcal per dag. Lijkt op een voedingsdagboek of calorieteller-app.">
<style>
{header}{css}</style>
</head>
<body>
{body}
<script>
{js}</script>
</body>
</html>
"""
(ROOT / "artifact/index.html").write_text(html)
print("geschreven:", len(html), "bytes")

"""Tableau de bord local (page HTML statique) : prévision probabiliste de demain pour chaque ville.

Prend les prévisions courantes des 4 modèles (API Open-Meteo forecast), applique la recalibration EMOS
glissante apprise par rolling.py (derniers jours connus), et affiche la distribution par tranche. Aucune donnée de marché, aucun pari.
Usage : python dashboard.py   -> results/dashboard.html
"""
import base64
import json
from datetime import datetime, timezone

import httpx
import numpy as np
import pandas as pd

from config import BUCKET, CITIES, MODELS, RESULTS
from engine import bot_mu_sigma, buckets, emos_mu_sigma, normal_bucket_probs

URL = "https://api.open-meteo.com/v1/forecast"


def tomorrow_forecasts(client):
    out = {}
    for city, (st, lat, lon, tz, unit) in CITIES.items():
        r = client.get(URL, params={"latitude": lat, "longitude": lon, "daily": "temperature_2m_max",
                                    "models": ",".join(MODELS), "timezone": tz, "forecast_days": 3,
                                    "temperature_unit": "fahrenheit" if unit == "F" else "celsius"}, timeout=60)
        r.raise_for_status()
        d = r.json()["daily"]
        vals = {m: d.get(f"temperature_2m_max_{m}", [None, None])[1] for m in MODELS}
        out[city] = (d["time"][1], {m: v for m, v in vals.items() if v is not None})
    return out


def img(path):
    return f'<img src="data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}" style="max-width:100%">' \
        if path.exists() else ""


def main():
    params = json.loads((RESULTS / "rolling_lead1.json").read_text())["params"]
    scores = pd.read_csv(RESULTS / "scores_lead1.csv")
    with httpx.Client() as c:
        fc = tomorrow_forecasts(c)
    cards = []
    for city, (date, vals) in fc.items():
        unit = CITIES[city][4]
        mu, sd = bot_mu_sigma(pd.Series(vals), unit)
        if city in params:
            mu, sd = emos_mu_sigma(params[city], mu, sd)
        w = BUCKET[unit]
        edges = buckets(unit, mu - 3 * sd, mu + 3 * sd)
        pr = normal_bucket_probs(mu, sd, edges, w)
        rows = "".join(
            f"<tr><td>{int(e)}{'–' + str(int(e + w - 1)) if w > 1 else ''} °{unit}</td>"
            f"<td><div class='bar' style='width:{p * 300:.0f}px'></div> {p:.0%}</td></tr>"
            for e, p in zip(edges, pr) if p >= 0.01)
        models = ", ".join(f"{m.split('_')[0]} {v:.1f}" for m, v in vals.items())
        cards.append(f"<div class='card'><h3>{city} <small>{date} · station {CITIES[city][0]}</small></h3>"
                     f"<p>Max attendu {mu:.1f} °{unit} (écart-type {sd:.1f}) · modèles : {models}</p>"
                     f"<table>{rows}</table></div>")
    tot = scores[scores["ville"] != "NYC_JFK"].groupby("méthode")[["brier", "crps"]].mean().round(3).to_html()
    html = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Moteur de probabilités météo</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1100px;margin:2em auto;padding:0 1em;color:#222}}
.card{{border:1px solid #ddd;border-radius:8px;padding:.8em 1.2em;margin:1em 0}} small{{color:#777;font-weight:normal}}
.bar{{display:inline-block;height:.8em;background:#1b9e77;vertical-align:middle}} td{{padding:2px 8px}}</style></head>
<body><h1>Température max de demain : distribution recalibrée</h1>
<p>Généré le {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Prévisions ECMWF IFS, GFS, ICON, GEM,
recalibrées par EMOS glissant (paramètres réappris sur les derniers jours connus, voir README). Outil d'analyse : aucun pari, aucune donnée de marché.</p>
<h2>Qualité hors échantillon (juil. 2025 → déc. 2026)</h2>{tot}
{img(RESULTS / 'reliability_lead1.png')}{img(RESULTS / 'brier_by_city_lead1.png')}
<h2>Prévisions par ville</h2>{''.join(cards)}</body></html>"""
    (RESULTS / "dashboard.html").write_text(html, encoding="utf-8")
    print(f"-> {RESULTS / 'dashboard.html'}")


if __name__ == "__main__":
    main()

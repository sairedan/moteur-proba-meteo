"""Exporte les prévisions recalibrées (EMOS figé) d'aujourd'hui, demain et après-demain, en °C.

Aujourd'hui et demain : paramètres lead 1 ; après-demain : lead 2. Loi normale sur la température continue.
Usage : python export_json.py   -> results/previsions.json
"""
import io
import json
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from config import CITIES, MODELS, RESULTS
from engine import bot_mu_sigma, emos_mu_sigma

ICAO = {"LGA": "KLGA", "JFK": "KJFK", "MIA": "KMIA", "DAL": "KDAL", "SEA": "KSEA"}
# heure du dernier run connue avec certitude pour ces deux modèles seulement
META = {"ecmwf_ifs025": "ecmwf_ifs025", "gfs_seamless": "ncep_gfs025"}


def fetch_metar(client):
    """METAR des trois derniers jours, toutes stations en une requête (IEM limite la cadence)."""
    now = datetime.now(timezone.utc).date()
    a, b = now - timedelta(days=1), now + timedelta(days=2)
    params = [("station", v[0]) for v in CITIES.values()] + [
        ("data", "tmpf"), ("year1", a.year), ("month1", a.month), ("day1", a.day), ("year2", b.year),
        ("month2", b.month), ("day2", b.day), ("tz", "Etc/UTC"), ("format", "onlycomma"), ("missing", "M")]
    for attempt in range(4):
        r = client.get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", params=params)
        if r.status_code != 429:
            break
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df["tmpf"] = pd.to_numeric(df["tmpf"], errors="coerce")
    df["t"] = pd.to_datetime(df["valid"], utc=True)
    return df.dropna(subset=["tmpf"])


def observed_max(metar, st, tz):
    """Max METAR depuis minuit local, en °C, avec l'heure du dernier relevé (UTC)."""
    z = ZoneInfo(tz)
    d = metar[metar["station"] == st]
    d = d[d["t"].dt.tz_convert(z).dt.date == datetime.now(z).date()]
    if not len(d):
        return None
    return {"max_c": round((d["tmpf"].max() - 32) * 5 / 9, 1), "n": len(d), "dernier_utc": d["t"].max().strftime("%d %H:%M")}


def main():
    par = {l: json.loads((RESULTS / f"emos_params_{l}.json").read_text()) for l in ("lead1", "lead2")}
    sc = {l: pd.read_csv(RESULTS / f"scores_{l}.csv").set_index(["ville", "méthode"])["brier"] for l in par}
    out = {"genere_utc": f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M}", "runs_utc": {}, "stations": []}
    with httpx.Client(timeout=60) as c:
        metar = fetch_metar(c)
        for m, name in META.items():
            r = c.get(f"https://api.open-meteo.com/data/{name}/static/meta.json")
            out["runs_utc"][m.split("_")[0]] = (datetime.fromtimestamp(
                r.json()["last_run_initialisation_time"], timezone.utc).strftime("%Y-%m-%d %Hz") if r.is_success else None)
        for city, (st, lat, lon, tz, unit) in CITIES.items():
            r = c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lon, "hourly": "temperature_2m", "models": ",".join(MODELS),
                "timezone": tz, "forecast_days": 4, "temperature_unit": "fahrenheit" if unit == "F" else "celsius"})
            r.raise_for_status()
            h = pd.DataFrame(r.json()["hourly"])
            h["d"] = h["time"].str[:10]
            mx = h.groupby("d")[[f"temperature_2m_{m}" for m in MODELS]].max()
            mx.columns = list(MODELS)
            today = datetime.now(ZoneInfo(tz)).date()
            conv = (lambda x: (x - 32) * 5 / 9) if unit == "F" else (lambda x: x)
            k = 5 / 9 if unit == "F" else 1.0
            jours = []
            for i, lead in enumerate(("lead1", "lead1", "lead2")):
                day = str(today + timedelta(days=i))
                mu, sd = emos_mu_sigma(par[lead][city], *bot_mu_sigma(mx.loc[day], unit))
                jours.append({"date": day, "mu_c": round(float(conv(mu)), 2), "sigma_c": round(float(sd * k), 2), "lead": lead[-1],
                              "modeles_c": {m.split("_")[0]: round(float(conv(v)), 1) for m, v in mx.loc[day].items() if pd.notna(v)}})
            out["stations"].append({
                "ville": city, "station": ICAO.get(st, st), "unite": unit, "heure_locale": f"{datetime.now(ZoneInfo(tz)):%H:%M}",
                "observe_aujourdhui": observed_max(metar, st, tz), "jours": jours,
                "brier": {l: {n: round(float(sc[l][city, m]), 3) for n, m in
                              (("emos", "EMOS"), ("bot", "bot brut"), ("clim", "climatologie"))} for l in sc}})
    (RESULTS / "previsions.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()

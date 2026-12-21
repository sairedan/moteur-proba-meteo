"""Génère predict_cloud.py : script autonome (numpy, requests) avec les coefficients EMOS figés en dur.
Usage : python build_cloud.py   -> predict_cloud.py à la racine, results/market_fixed_scores.csv"""
import json

import numpy as np
import pandas as pd

from config import CITIES, RESULTS, ROOT
import market_stations as ms
from engine import brier_buckets, buckets, emos_mu_sigma, fit_emos, normal_bucket_probs
from export_json import ICAO
from rolling import SPLIT


def brier(mu, sd, y):
    out = []
    for m, s, v in zip(mu, sd, y):
        e = buckets("F", min(m - 5 * s, v - 4), max(m + 5 * s, v + 4))
        out.append(brier_buckets(normal_bucket_probs(m, s, e, 2.0), e, 2.0, v))
    return round(float(np.mean(out)), 3)


def main():
    st = {}
    par = {l: json.loads((RESULTS / f"emos_params_{l}.json").read_text()) for l in ("lead1", "lead2")}
    sc = {l: pd.read_csv(RESULTS / f"scores_{l}.csv").set_index(["ville", "méthode"])["brier"] for l in par}
    cli = {v[1] for v in ms.MARKETS.values()}
    for city, (s, lat, lon, tz, unit) in CITIES.items():
        if city in cli:
            continue
        st[ICAO.get(s, s)] = [city, s, lat, lon, tz, unit, "METAR", *[[round(x, 5) for x in par[l][city]] for l in par],
                              *[[round(float(sc[l][city, m]), 3) for m in ("EMOS", "bot brut", "climatologie")] for l in par]]
    rows = []
    for nom, (serie, s, lat, lon, tz) in ms.MARKETS.items():
        ps, bs = [], []
        for l in ("lead1", "lead2"):
            d = ms.table(s, l)
            tr, te = d[d.index < SPLIT], d[d.index >= SPLIT]
            p = fit_emos(tr["mu"], tr["sd"], tr["y"])
            b = [brier(*emos_mu_sigma(p, te["mu"], te["sd"]), te["y"]), brier(te["mu"], te["sd"], te["y"]), None]
            ps.append([round(float(x), 5) for x in p]); bs.append(b)
            rows.append((s, l, len(tr), len(te), b[0], b[1]))
        st[s + "_CLI"] = [nom, s[1:], lat, lon, tz, "F", "CLI", *ps, *bs]
    sc = pd.DataFrame(rows, columns=["station", "lead", "appr", "test", "emos_fige", "bot"])
    sc.to_csv(RESULTS / "market_fixed_scores.csv", index=False)
    print(sc.to_string(index=False))
    body = "ST = {\n" + "".join(f" {k!r}: {v!r},\n" for k, v in st.items()) + "}\n"
    (ROOT / "predict_cloud.py").write_text(TEMPLATE.replace("#ST#\n", body), encoding="utf-8", newline="\n")


TEMPLATE = '''"""Prévisions de température max recalibrées (EMOS figé, appris avant juillet 2025). Autonome : numpy, requests.
Usage : python predict_cloud.py > previsions.json
mu_c, sigma_c : loi normale sur la température continue, en °C. Lead 1 : aujourd'hui et demain ; lead 2 : J+2.
Lead 3 (J+3) : NON calibré, coefficients du lead 2 et sigma élargi du rapport sigma2/sigma1 (extrapolation).
"""
import csv, io, json, sys, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import numpy as np
import requests

MODELS = {"ecmwf_ifs025": 0.40, "gfs_seamless": 0.25, "icon_seamless": 0.25, "gem_seamless": 0.10}
# clé : [ville, station IEM, lat, lon, fuseau, unité des coefficients, vérité terrain, (a,b,c,d) lead1, lead2,
#        Brier test lead1 [emos, bot, clim], lead2]
#ST#

def get(url, params, tries=4):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=(10, 60))
            if r.status_code != 429 and r.status_code < 500:
                break
        except requests.RequestException:
            if i == tries - 1:
                raise
        if i < tries - 1:
            time.sleep(5 * (i + 1))
    r.raise_for_status()
    return r


def raw(vals, unit):
    """Moyenne pondérée et écart-type entre modèles (plancher 2 °F)."""
    w = np.array([MODELS[m] for m in vals]); v = np.array(list(vals.values()), float)
    floor = 2.0 if unit == "F" else 2.0 * 5 / 9
    return float((w * v).sum() / w.sum()), max(float(np.std(v)) if len(v) > 1 else floor * 1.25, floor)


def emos(p, mu, s):
    return p[0] + p[1] * mu, float(np.sqrt(max(p[2] ** 2 + p[3] ** 2 * s ** 2, 1e-4)))


def observed():
    """Max METAR depuis minuit local (°C). En cas d'échec, champ obs absent."""
    now = datetime.now(timezone.utc).date(); a, b = now - timedelta(days=1), now + timedelta(days=2)
    q = [("station", s) for s in sorted({v[1] for v in ST.values()})] + [
        ("data", "tmpf"), ("year1", a.year), ("month1", a.month), ("day1", a.day), ("year2", b.year), ("month2", b.month),
        ("day2", b.day), ("tz", "Etc/UTC"), ("format", "onlycomma"), ("missing", "M")]
    out = {}
    for r in csv.DictReader(io.StringIO(get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", q, tries=2).text)):
        if r["tmpf"] not in ("M", "", None):
            out.setdefault(r["station"], []).append(
                (datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc), float(r["tmpf"])))
    return out


def main():
    try:
        obs = observed()
    except Exception as e:
        print("obs indisponible :", e, file=sys.stderr); obs = {}
    res = {"genere_utc": f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M}", "cols_jour": "date,mu_c,sigma_c,lead,[ecmwf,gfs,icon,gem]_c",
           "cols_brier": "[emos,bot,clim]", "s": []}
    for key, (ville, iem, lat, lon, tz, unit, truth, p1, p2, b1, b2) in ST.items():
        z = ZoneInfo(tz); today = datetime.now(z).date()
        h = get("https://api.open-meteo.com/v1/forecast", {
            "latitude": lat, "longitude": lon, "hourly": "temperature_2m", "models": ",".join(MODELS), "timezone": tz,
            "forecast_days": 5, "temperature_unit": "fahrenheit" if unit == "F" else "celsius"}).json()["hourly"]
        c = (lambda x: (x - 32) * 5 / 9) if unit == "F" else (lambda x: x)
        k = 5 / 9 if unit == "F" else 1.0
        jours = []
        for i in range(4):
            day = str(today + timedelta(days=i)); vals = {}
            for m in MODELS:
                x = [v for t, v in zip(h["time"], h[f"temperature_2m_{m}"]) if t[:10] == day and v is not None]
                if len(x) >= 20:
                    vals[m] = max(x)
            if not vals:
                continue
            mu0, s0 = raw(vals, unit); lead = max(i, 1)
            mu, sd = emos(p1 if lead == 1 else p2, mu0, s0)
            if lead == 3:
                sd *= max(1.0, sd / emos(p1, mu0, s0)[1])
            jours.append([day, round(c(mu), 2), round(sd * k, 2), lead, [round(c(vals[m]), 1) if m in vals else None for m in MODELS]])
        o = [(t, v) for t, v in obs.get(iem, []) if t.astimezone(z).date() == today]
        e = {"v": ville, "st": key, "u": unit, "verite": truth, "hl": f"{datetime.now(z):%H:%M}", "aujourdhui": str(today), "j": jours, "b1": b1, "b2": b2}
        if o:
            e["obs"] = {"max_c": round((max(v for _, v in o) - 32) * 5 / 9, 1), "n": len(o), "dernier_utc": max(t for t, _ in o).strftime("%d %H:%M")}
        res["s"].append(e)
    json.dump(res, sys.stdout, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
'''

if __name__ == "__main__":
    main()

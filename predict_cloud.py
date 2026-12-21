"""Prévisions de température max recalibrées (EMOS figé, appris avant juillet 2025). Autonome : numpy, requests.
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
ST = {
 'KLGA': ['NYC', 'LGA', 40.7769, -73.874, 'America/New_York', 'F', 'METAR', [3.081, 0.972, -1.57, 0.747], [4.081, 0.953, -1.43, -0.94], [0.736, 0.766, 0.934], [0.764, 0.793, 0.935]],
 'KJFK': ['NYC_JFK', 'JFK', 40.6413, -73.7781, 'America/New_York', 'F', 'METAR', [5.143, 0.949, -1.59, -0.723], [6.327, 0.925, -2.022, -0.644], [0.788, 0.758, 0.928], [0.785, 0.792, 0.928]],
 'KMIA': ['MIAMI', 'MIA', 25.7959, -80.287, 'America/New_York', 'F', 'METAR', [-1.375, 1.034, 0.0, 0.724], [-0.0, 1.013, 0.931, 0.463], [0.65, 0.794, 0.826], [0.648, 0.735, 0.825]],
 'KDAL': ['DALLAS', 'DAL', 32.8471, -96.8518, 'America/Chicago', 'F', 'METAR', [4.009, 0.955, 1.402, 0.839], [4.338, 0.946, 1.069, 1.05], [0.74, 0.769, 0.925], [0.782, 0.82, 0.923]],
 'KSEA': ['SEATTLE', 'SEA', 47.4502, -122.3088, 'America/Los_Angeles', 'F', 'METAR', [1.049, 1.003, 0.0, 0.877], [1.483, 0.993, -0.0, 0.995], [0.706, 0.752, 0.914], [0.746, 0.777, 0.914]],
 'CYYZ': ['TORONTO', 'CYYZ', 43.6777, -79.6248, 'America/Toronto', 'C', 'METAR', [0.87, 0.963, 0.012, 0.867], [1.011, 0.966, 0.588, 1.027], [0.721, 0.771, 0.947], [0.768, 0.811, 0.947]],
 'EGLC': ['LONDON', 'EGLC', 51.5048, 0.0495, 'Europe/London', 'C', 'METAR', [0.534, 0.996, -0.0, 0.861], [0.616, 0.991, -0.113, 0.965], [0.688, 0.719, 0.935], [0.734, 0.76, 0.935]],
 'LFPB': ['PARIS', 'LFPB', 48.9694, 2.4414, 'Europe/Paris', 'C', 'METAR', [0.258, 1.02, -0.0, 0.854], [0.373, 1.019, 0.0, 0.958], [0.707, 0.751, 0.943], [0.747, 0.789, 0.943]],
 'RKSI': ['SEOUL', 'RKSI', 37.4602, 126.4407, 'Asia/Seoul', 'C', 'METAR', [0.774, 1.054, -0.867, 0.532], [0.869, 1.045, 0.821, 0.595], [0.804, 0.856, 0.929], [0.812, 0.866, 0.928]],
 'RJTT': ['TOKYO', 'RJTT', 35.5494, 139.7798, 'Asia/Tokyo', 'C', 'METAR', [0.988, 0.977, 0.592, 0.685], [0.913, 0.981, -0.804, 0.575], [0.766, 0.768, 0.928], [0.782, 0.785, 0.929]],
 'VILK': ['LUCKNOW', 'VILK', 26.7606, 80.8893, 'Asia/Kolkata', 'C', 'METAR', [2.112, 0.913, -0.661, 0.615], [3.123, 0.881, 0.94, -0.576], [0.774, 0.764, 0.894], [0.808, 0.788, 0.893]],
 'KNYC_CLI': ['New York (Central Park)', 'NYC', 40.7789, -73.9692, 'America/New_York', 'F', 'CLI', [5.0963, 0.93913, 1.42761, -0.78601], [5.88752, 0.92733, 1.34929, 0.98502], [0.74, 0.787, None], [0.767, 0.811, None]],
 'KMIA_CLI': ['Miami (aéroport)', 'MIA', 25.7959, -80.287, 'America/New_York', 'F', 'CLI', [0.0122, 1.02742, 0.00315, 0.68589], [0.00036, 1.02303, 0.57188, 0.54883], [0.643, 0.891, None], [0.65, 0.815, None]],
 'KDFW_CLI': ['Dallas (DFW)', 'DFW', 32.8998, -97.0403, 'America/Chicago', 'F', 'CLI', [5.64659, 0.94352, 2.06832, 0.65128], [5.55322, 0.9382, 1.89029, -0.95312], [0.762, 0.841, None], [0.789, 0.828, None]],
 'KSEA_CLI': ['Seattle (SeaTac)', 'SEA', 47.4502, -122.3088, 'America/Los_Angeles', 'F', 'CLI', [1.01479, 1.01507, 3e-05, 0.88292], [1.39961, 1.00643, 3e-05, 0.9769], [0.712, 0.819, None], [0.75, 0.826, None]],
}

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

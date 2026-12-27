"""Tableau de bord en direct : prévisions du moteur contre prix publics Kalshi. Lecture seule, aucun ordre.

Usage : python live.py   -> ouvre http://127.0.0.1:8765
Prix relus toutes les 20 s, prévisions toutes les 30 min. Jours affichés : aujourd'hui, demain, après-demain (glissants).
Simulation : le premier signal vu sur un contrat de demain ou d'après-demain est noté dans data/journal_simulation.csv
(prix affiché, frais compris ; la page compte 100 contrats fictifs par position), puis soldé avec le résultat officiel publié par Kalshi.
Comparaison : la veille à partir de 21h UTC, toutes les probabilités moteur et marché sont notées une fois dans
data/moteur_vs_marche.csv, puis notées au score de Brier.
"""
import csv
import json
import os
import threading
import time
import traceback
import webbrowser
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

import market_stations as ms
from config import CITIES, DATA, MODELS, RESULTS
from engine import bot_mu_sigma, emos_mu_sigma
from signals import SEUIL, VOLUME_MIN, contract_prob, fee, gaps, signal

PORT = 8765
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
JOURNAL = DATA / "journal_simulation.csv"
COMPAR = DATA / "moteur_vs_marche.csv"
STRATEGIE = Path(__file__).resolve().parents[1] / "track" / "strategie.csv"
COLS_CMP = ["releve_utc", "ticker", "ville", "jour", "contrat", "proba_moteur", "prix_marche", "resultat"]
ARRET_MIN = 100
FIN_ANCIENNE = "2026-12-28"  # ancienne règle : plus de nouvelle position ensuite (results/strategie_direct.md)
AVANT_H = 3  # comparaison notée à partir de 21h UTC la veille, une seule fois par ville et par jour
COLS = ["vu_utc", "ticker", "ville", "jour", "contrat", "cote", "prix", "proba_moteur", "ecart", "resultat", "gain"]
MOIS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()

LOCK = threading.Lock()
STATE = {"forecasts": {}, "observed": {}, "markets": {}, "t_prev": None, "t_prix": None, "erreurs": {}}
HIST = defaultdict(lambda: deque(maxlen=1500))  # ticker -> (heure, prix moyen)

NOMS = {"NYC": "New York (LaGuardia)", "NYC_JFK": "New York (JFK)", "DALLAS": "Dallas (Love Field)",
        "TORONTO": "Toronto", "LONDON": "Londres", "PARIS": "Paris", "SEOUL": "Séoul",
        "TOKYO": "Tokyo", "LUCKNOW": "Lucknow"}


def places():
    """(clé, nom, série Kalshi ou None, station IEM, lat, lon, fuseau, unité)"""
    for nom, (serie, st, lat, lon, tz) in ms.MARKETS.items():
        yield st, nom, serie, st[1:], lat, lon, tz, "F"
    for k, nom in NOMS.items():
        st, lat, lon, tz, unit = CITIES[k]
        yield k, nom, None, st, lat, lon, tz, unit


def params(key, lead):
    f = json.loads((RESULTS / "market_params.json").read_text()) if key.startswith("K") else None
    if f:
        return f[key][lead]
    return json.loads((RESULTS / f"emos_params_{lead}.json").read_text())[key]


def fetch(client, url, params=None, tries=4):
    """GET avec nouvelles tentatives sur panne passagère (429, 5xx, réseau)."""
    for i in range(tries):
        try:
            r = client.get(url, params=params)
            if r.status_code != 429 and r.status_code < 500:
                break
        except httpx.TransportError:
            if i == tries - 1:
                raise
        if i < tries - 1:
            time.sleep(3 * 2 ** i)
    r.raise_for_status()
    return r


def load_forecasts(client):
    out = {}
    for key, nom, serie, st, lat, lon, tz, unit in places():
        r = fetch(client, "https://api.open-meteo.com/v1/forecast", {
            "latitude": lat, "longitude": lon, "hourly": "temperature_2m", "models": ",".join(MODELS), "timezone": tz,
            "forecast_days": 4, "temperature_unit": "fahrenheit" if unit == "F" else "celsius"})
        h = pd.DataFrame(r.json()["hourly"])
        mx = h.groupby(h["time"].str[:10])[[f"temperature_2m_{m}" for m in MODELS]].max()
        mx.columns = list(MODELS)
        jours = {}
        for i, day in enumerate(mx.index):
            mu, sd = emos_mu_sigma(params(key, "lead1" if i < 2 else "lead2"), *bot_mu_sigma(mx.loc[day], unit))
            if serie:
                sd *= ms.ELARGI
            if pd.notna(mu):
                jours[day] = {"mu": float(mu), "sd": float(sd),
                              "modeles": {m.split("_")[0]: float(v) for m, v in mx.loc[day].items() if pd.notna(v)}}
        out[key] = {"nom": nom, "serie": serie, "tz": tz, "unite": unit, "jours": jours}
    return out


def load_observed(client):
    now = datetime.now(timezone.utc).date()
    a, b = now - timedelta(days=1), now + timedelta(days=2)
    pl = list(places())
    r = fetch(client, "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", [
        *{("station", p[3]) for p in pl}, ("data", "tmpf"), ("year1", a.year), ("month1", a.month), ("day1", a.day),
        ("year2", b.year), ("month2", b.month), ("day2", b.day), ("tz", "Etc/UTC"), ("format", "onlycomma"), ("missing", "M")])
    rows = list(csv.DictReader(r.text.splitlines()))
    out = {}
    for key, _, _, st, _, _, tz, unit in pl:
        z = ZoneInfo(tz)
        vals = []
        for d in rows:
            if d["station"] == st and d["tmpf"] not in ("M", ""):
                t = datetime.strptime(d["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).astimezone(z)
                if t.date() == datetime.now(z).date():
                    vals.append((float(d["tmpf"]), f"{t:%H:%M}"))
        if vals:
            v = max(vals)[0]
            out[key] = {"jour": str(datetime.now(z).date()), "max": v if unit == "F" else (v - 32) * 5 / 9, "heure": vals[-1][1]}
    return out


def ticker_day(ticker):
    d = ticker.split("-")[1]
    return f"20{d[:2]}-{MOIS.index(d[2:5]) + 1:02d}-{d[5:]}"


def load_markets(client):
    out = {}
    for _, (serie, *_x) in ms.MARKETS.items():
        r = fetch(client, f"{KALSHI}/markets", {"series_ticker": serie, "status": "open", "limit": 100})
        days = defaultdict(list)
        for m in r.json()["markets"]:
            num = lambda k: float(m[k]) if m.get(k) not in (None, "") else None
            f, c = m.get("floor_strike"), m.get("cap_strike")
            lib = f"{f:g} à {c:g} °F" if f is not None and c is not None else (f"{f + 1:g} °F ou plus" if c is None else f"{c - 1:g} °F ou moins")
            days[ticker_day(m["ticker"])].append({"ticker": m["ticker"], "contrat": lib, "floor": f, "cap": c, "bid": num("yes_bid_dollars"),
                                                  "ask": num("yes_ask_dollars"), "volume": num("volume_fp") or num("volume")})
        for d in days.values():
            d.sort(key=lambda x: x["floor"] if x["floor"] is not None else -999)
        out[serie] = dict(days)
        time.sleep(0.2)
    return out


def snapshot():
    """Tout ce que la page affiche, recalculé à chaque demande."""
    with LOCK:
        fc, obs, mk = STATE["forecasts"], STATE["observed"], STATE["markets"]
        villes = []
        for key, f in fc.items():
            today = datetime.now(ZoneInfo(f["tz"])).date()
            jours = []
            for i in range(3):
                day = str(today + timedelta(days=i))
                if day not in f["jours"]:
                    continue
                p, o = f["jours"][day], obs.get(key)
                o = o if o and o["jour"] == day else None
                rows = []
                for c in mk.get(f["serie"], {}).get(day, []):
                    pr = contract_prob(p["mu"], p["sd"], c["floor"], c["cap"], o["max"] if o else None)
                    yes, no = gaps(pr, c["bid"], c["ask"])
                    rows.append({**c, "proba": pr, "ecart_oui": yes, "ecart_non": no, "hist": [x[1] for x in list(HIST[c["ticker"]])[-90:]]})
                jours.append({"date": day, "decalage": i, **p, "observe": o, "contrats": rows})
            villes.append({"cle": key, "nom": f["nom"], "unite": f["unite"], "kalshi": bool(f["serie"]), "jours": jours,
                           "heure": f"{datetime.now(ZoneInfo(f['tz'])):%H:%M}"})
        return {"villes": villes, "t_prev": STATE["t_prev"], "t_prix": STATE["t_prix"], "seuil": SEUIL, "volume_min": VOLUME_MIN,
                "erreurs": STATE["erreurs"], "calibration": calibration_date(), "simulation": read_csv(JOURNAL), "strategie": read_csv(STRATEGIE), "bilan": bilan(read_csv(COMPAR))}


def calibration_date():
    """Dernier relevé officiel entré dans la recalibration des stations Kalshi (la plus ancienne des quatre)."""
    f = RESULTS / "market_params.json"
    return min(v["dernier_jour"] for v in json.loads(f.read_text()).values()) if f.exists() else None


def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def update_tracks():
    """Note les nouveaux signaux, et une fois par ville et par jour toutes les probabilités moteur / marché."""
    snap, now = snapshot(), datetime.now(timezone.utc)
    sig, cmp_ = read_csv(JOURNAL), read_csv(COMPAR)
    n0, seen, done = (len(sig), len(cmp_)), {r["ticker"] for r in sig}, {(r["ville"], r["jour"]) for r in cmp_}
    for v in snap["villes"]:
        for j in v["jours"]:
            if j["decalage"] == 0 or not j["contrats"]:  # le jour même, le marché voit les relevés : rien n'est noté
                continue
            for c in j["contrats"]:
                s = signal(c["proba"], c["bid"], c["ask"])
                if f"{now:%Y-%m-%d}" < FIN_ANCIENNE and s and (c["volume"] or 0) >= VOLUME_MIN and c["ticker"] not in seen:
                    prix = c["ask"] if s["cote"] == "OUI" else 1 - c["bid"]
                    sig.append({"vu_utc": f"{now:%Y-%m-%d %H:%M}", "ticker": c["ticker"], "ville": v["nom"],
                                "jour": j["date"], "contrat": c["contrat"], "cote": s["cote"], "prix": round(prix, 4),
                                "proba_moteur": round(c["proba"], 4), "ecart": round(s["ecart"], 4), "resultat": "", "gain": ""})
            ouverture = datetime.fromisoformat(j["date"]).replace(tzinfo=timezone.utc) - timedelta(hours=AVANT_H)
            if j["decalage"] == 1 and now >= ouverture and (v["nom"], j["date"]) not in done:
                if all(c["bid"] is not None and c["ask"] is not None for c in j["contrats"]):
                    cmp_ += [{"releve_utc": f"{now:%Y-%m-%d %H:%M}", "ticker": c["ticker"], "ville": v["nom"], "jour": j["date"],
                              "contrat": c["contrat"], "proba_moteur": round(c["proba"], 4),
                              "prix_marche": round((c["bid"] + c["ask"]) / 2, 4), "resultat": ""} for c in j["contrats"]]
    if len(sig) != n0[0]:
        write_csv(JOURNAL, COLS, sig)
    if len(cmp_) != n0[1]:
        write_csv(COMPAR, COLS_CMP, cmp_)


def settle_tracks(client):
    """Ajoute le résultat officiel publié par Kalshi aux contrats échus."""
    sig, cmp_, cache = read_csv(JOURNAL), read_csv(COMPAR), {}
    today = str(datetime.now(timezone.utc).date())

    def result(ticker):
        if ticker not in cache:
            r = fetch(client, f"{KALSHI}/markets/{ticker}")
            cache[ticker] = r.json().get("market", {}).get("result")
            time.sleep(0.1)
        return cache[ticker] if cache[ticker] in ("yes", "no") else None

    changed = [False, False]
    for r in sig:
        res = result(r["ticker"]) if not r["resultat"] and r["jour"] < today else None
        if res:
            gagne = (res == "yes") == (r["cote"] == "OUI")
            r["resultat"], r["gain"] = "gagné" if gagne else "perdu", round(gagne - float(r["prix"]) - fee(float(r["prix"])), 4)
            changed[0] = True
    for r in cmp_:
        res = result(r["ticker"]) if not r["resultat"] and r["jour"] < today else None
        if res:
            r["resultat"], changed[1] = res, True
    if changed[0]:
        write_csv(JOURNAL, COLS, sig)
    if changed[1]:
        write_csv(COMPAR, COLS_CMP, cmp_)


def bilan(rows):
    """Brier moyen par ville-jour soldé, moteur contre marché (prix ramenés à une somme de 1). Plus bas = mieux."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["ville"], r["jour"]].append(r)
    ecarts, moteur, marche = [], [], []
    for g in groups.values():
        if [r["resultat"] for r in g].count("yes") != 1 or any(not r["resultat"] for r in g):
            continue
        tot = sum(float(r["prix_marche"]) for r in g)
        hit = [r["resultat"] == "yes" for r in g]
        a = sum((float(r["proba_moteur"]) - h) ** 2 for r, h in zip(g, hit))
        b = sum((float(r["prix_marche"]) / tot - h) ** 2 for r, h in zip(g, hit))
        moteur.append(a), marche.append(b), ecarts.append(a - b)
    n = len(ecarts)
    if not n:
        return {"notes": len(groups), "soldes": 0, "arret": False}
    m = sum(ecarts) / n
    se = (sum((e - m) ** 2 for e in ecarts) / (n - 1) / n) ** 0.5 if n > 1 else None
    return {"notes": len(groups), "soldes": n, "moteur": sum(moteur) / n, "marche": sum(marche) / n,
            "ecart": m, "marge": 1.96 * se if se is not None else None,
            # critère d'arrêt fixé le 23/12/2026 : au moins ARRET_MIN ville-jours et écart positif au-delà de la marge
            "arret": n >= ARRET_MIN and m - 1.96 * se > 0}


def loop(name, fn, every):
    def run():
        with httpx.Client(timeout=httpx.Timeout(60, connect=10)) as client:
            while True:
                try:
                    fn(client)
                    STATE["erreurs"].pop(name, None)
                    wait = every
                except Exception as e:
                    traceback.print_exc()
                    STATE["erreurs"][name] = type(e).__name__
                    wait = max(every, 60)
                time.sleep(wait)
    threading.Thread(target=run, daemon=True).start()


def step_forecasts(client):
    last = min(v["dernier_jour"] for v in json.loads((RESULTS / "market_params.json").read_text()).values())
    if not os.environ.get("CI") and (datetime.now().date() - datetime.fromisoformat(last).date()).days > 4:  # recalibration périodique, sur le PC seulement
        ms.refresh()
    fc = load_forecasts(client)
    with LOCK:
        STATE["forecasts"], STATE["t_prev"] = fc, time.time()


def step_observed(client):
    o = load_observed(client)
    with LOCK:
        STATE["observed"] = o


def step_markets(client):
    mk = load_markets(client)
    now = time.time()
    with LOCK:
        STATE["markets"], STATE["t_prix"] = mk, now
        for days in mk.values():
            for rows in days.values():
                for c in rows:
                    if c["bid"] is not None and c["ask"] is not None:
                        HIST[c["ticker"]].append((now, round((c["bid"] + c["ask"]) / 2, 4)))
    if STATE["forecasts"]:
        update_tracks()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/etat":
            body, typ = json.dumps(snapshot(), ensure_ascii=False).encode(), "application/json"
        elif self.path == "/":
            body, typ = (Path(__file__).parent / "live.html").read_bytes(), "text/html"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", f"{typ}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    loop("prévisions", step_forecasts, 1800)
    loop("relevés", step_observed, 600)
    loop("prix", step_markets, 20)
    loop("résultats", settle_tracks, 1800)
    print(f"Tableau de bord : http://127.0.0.1:{PORT}  (Ctrl+C pour arrêter)", flush=True)
    webbrowser.open(f"http://127.0.0.1:{PORT}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

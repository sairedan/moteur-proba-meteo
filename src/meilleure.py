"""La stratégie suivie en direct depuis le 27/12/2026 : candidat C3 de results/avantage_protocole.md, réglages figés.

La veille au soir, une seule fois par ville : moyenne de cinq modèles (GFS compté double, comme au test), recalée sur
les 45 derniers relevés connus, mélangée au prix du marché (60 % modèles, 40 % marché) ; position fictive si l'écart
net de frais atteint 12 points et le volume 100 contrats. Aucun ordre. Voir results/strategie_direct.md.
"""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import live
import market_stations as ms
from config import DATA, ROOT
from signals import VOLUME_MIN, contract_prob, fee, signal

FICHIER = ROOT / "track" / "strategie.csv"
COLS = ["releve_utc", "ticker", "ville", "jour", "contrat", "proba", "bid", "ask", "volume", "cote", "prix", "resultat", "gain"]
POIDS = {"ecmwf_ifs025": 1, "gfs_seamless": 2, "icon_seamless": 1, "gem_seamless": 1, "ncep_nbm_conus": 1}
K, W, SEUIL, FENETRE = 0.9, 0.6, 0.12, 45
URL = "https://previous-runs-api.open-meteo.com/v1/forecast"


def maxima(client, lat, lon, tz):
    """Par jour local : moyenne pondérée des maxima, prévision du moment (direct) et de la veille (apprentissage)."""
    h = pd.DataFrame(live.fetch(client, URL, {
        "latitude": lat, "longitude": lon, "timezone": tz, "temperature_unit": "fahrenheit", "models": ",".join(POIDS),
        "hourly": "temperature_2m,temperature_2m_previous_day1", "past_days": 60, "forecast_days": 3}).json()["hourly"])
    jour = h["time"].str[:10]
    out = []
    for var in ("temperature_2m", "temperature_2m_previous_day1"):
        mx = h.groupby(jour)[[f"{var}_{m}" for m in POIDS]].agg(lambda s: s.max() if s.notna().sum() >= 20 else np.nan)
        out.append((mx * list(POIDS.values())).sum(axis=1, skipna=False) / sum(POIDS.values()))
    return out


def recaler(passe, releves, jour):
    """(mu, sd) pour `jour` : régression relevé = a + b·prévision sur les relevés d'au moins deux jours avant."""
    fin = pd.Timestamp(jour) - pd.Timedelta(days=2)
    s = pd.DataFrame({"x": passe.set_axis(pd.to_datetime(passe.index)), "y": releves}).dropna()
    s = s[(s.index <= fin) & (s.index > fin - pd.Timedelta(days=FENETRE))]
    if len(s) < FENETRE * 0.7:
        return None
    b, a = np.polyfit(s["x"], s["y"], 1)
    return a, b, float(np.sqrt(((s["y"] - a - b * s["x"]) ** 2).mean())) * K


def melanger(modele, marche):
    z = np.exp((1 - W) * np.log(np.clip(marche, 1e-4, 1)) + W * np.log(np.clip(modele, 1e-4, 1)))
    return z / z.sum()


def decisions(contrats, mu, sd):
    """Probabilités mélangées et position éventuelle pour les six tranches d'un marché."""
    p = np.array([contract_prob(mu, sd, c["floor"], c["cap"]) for c in contrats])
    mil = np.array([(c["bid"] + c["ask"]) / 2 for c in contrats])
    p = melanger(p / p.sum(), mil / mil.sum())
    out = []
    for c, x in zip(contrats, p):
        s = signal(x, c["bid"], c["ask"], SEUIL) if (c["volume"] or 0) >= VOLUME_MIN else None
        prix = None if not s else (c["ask"] if s["cote"] == "OUI" else 1 - c["bid"])
        out.append({"ticker": c["ticker"], "contrat": c["contrat"], "proba": round(float(x), 4), "bid": c["bid"],
                    "ask": c["ask"], "volume": c["volume"], "cote": s["cote"] if s else "",
                    "prix": round(prix, 4) if s else "", "resultat": "", "gain": ""})
    return out


def jour_a_decider(now):
    """La veille entre 20h et 4h UTC (le test décidait à 23h UTC) ; None en dehors de cette fenêtre."""
    if now.hour >= 20:
        return str(now.date() + timedelta(days=1))
    return str(now.date()) if now.hour < 4 else None


def noter(client, now=None):
    now = now or datetime.now(timezone.utc)
    jour = jour_a_decider(now)
    if not jour:
        return
    rows = live.read_csv(FICHIER)
    deja = {(r["ville"], r["jour"]) for r in rows}
    obs = pd.read_csv(DATA / "obs_cli.csv", parse_dates=["date"])
    n0 = len(rows)
    for nom, (serie, st, lat, lon, tz) in ms.MARKETS.items():
        contrats = live.STATE["markets"].get(serie, {}).get(jour, [])
        if (nom, jour) in deja or len(contrats) != 6 or any(c["bid"] is None or c["ask"] is None for c in contrats):
            continue
        direct, veille = maxima(client, lat, lon, tz)
        fit = recaler(veille, obs[obs["station"] == st].set_index("date")["high"], jour)
        if fit is None or pd.isna(direct.get(jour)):
            continue
        a, b, sd = fit
        rows += [{"releve_utc": f"{now:%Y-%m-%d %H:%M}", "ville": nom, "jour": jour, **d}
                 for d in decisions(contrats, a + b * direct[jour], sd)]
    if len(rows) != n0:
        live.write_csv(FICHIER, COLS, rows)


def solder(client):
    rows, cache, change = live.read_csv(FICHIER), {}, False
    today = str(datetime.now(timezone.utc).date())
    for r in rows:
        if r["resultat"] or r["jour"] >= today:
            continue
        t = r["ticker"]
        if t not in cache:
            cache[t] = live.fetch(client, f"{live.KALSHI}/markets/{t}").json().get("market", {}).get("result")
        if cache[t] in ("yes", "no"):
            r["resultat"], change = cache[t], True
            if r["cote"]:
                prix = float(r["prix"])
                r["gain"] = round(float((cache[t] == "yes") == (r["cote"] == "OUI")) - prix - fee(prix), 4)
    if change:
        live.write_csv(FICHIER, COLS, rows)

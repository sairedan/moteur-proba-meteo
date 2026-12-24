"""La règle de la simulation rejouée sur les anciens prix Kalshi, hors période d'apprentissage du moteur.

Décision : la veille à 23h UTC (cours acheteur et vendeur à la clôture de la dernière heure). Moteur : la version
utilisée en ligne (EMOS 45 jours, prévisions à 24 h, incertitude x market_stations.ELARGI), qui n'utilise que des
relevés antérieurs de deux jours au moins. Lecture seule de données publiques.
Usage : python backtest_marche.py   -> data/kalshi_historique.csv, results/backtest_marche.json
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import numpy as np
import pandas as pd

import live
import market_stations as ms
from config import DATA, RESULTS
from rolling import SPLIT, rolling
from signals import VOLUME_MIN, contract_prob, fee, signal

CACHE = DATA / "kalshi_historique.csv"
COLS = ["ticker", "station", "jour", "floor", "cap", "resultat", "bid", "ask", "volume"]


def get(client, url, params=None):
    for i in range(60):
        try:
            r = client.get(url, params=params)
        except httpx.TransportError:
            time.sleep(5)
            continue
        if r.status_code != 429 and r.status_code < 500:
            break
        time.sleep(float(r.headers.get("x-ratelimit-reset", 1)) + 0.2)  # quota public de Kalshi
    r.raise_for_status()
    return r.json()


def marches(client):
    """Tous les contrats réglés des quatre séries, récents et archivés."""
    out = {}
    for serie, st, *_ in ms.MARKETS.values():
        for chemin, extra in (("/markets", {"status": "settled"}), ("/historical/markets", {})):
            cur = ""
            while True:
                d = get(client, live.KALSHI + chemin, {"series_ticker": serie, "limit": 1000, "cursor": cur, **extra})
                for m in d["markets"]:
                    jour = live.ticker_day(m["ticker"])
                    if jour >= str(SPLIT.date()) and m.get("result") in ("yes", "no"):
                        out[m["ticker"]] = (serie, st, jour, m.get("floor_strike"), m.get("cap_strike"), m["result"], chemin)
                cur = d.get("cursor")
                if not cur or (d["markets"] and live.ticker_day(d["markets"][-1]["ticker"]) < str(SPLIT.date())):
                    break
    return out


def cote(client, ticker, info):
    serie, st, jour, floor, cap, res, chemin = info
    fin = int((datetime.fromisoformat(jour).replace(tzinfo=timezone.utc) - timedelta(hours=1)).timestamp())
    base = f"/series/{serie}/markets/{ticker}" if chemin == "/markets" else f"/historical/markets/{ticker}"
    c = get(client, f"{live.KALSHI}{base}/candlesticks",
            {"start_ts": fin - 48 * 3600, "end_ts": fin, "period_interval": 60})["candlesticks"]
    c = [x for x in c if x["end_period_ts"] <= fin]

    def prix(x, k):
        v = x.get(k) or {}
        v = v.get("close_dollars", v.get("close"))
        return None if v is None else float(v)

    vol = sum(float(x.get("volume_fp", x.get("volume")) or 0) for x in c)
    dernier = c[-1] if c and fin - c[-1]["end_period_ts"] <= 3 * 3600 else {}
    return [ticker, st, jour, floor, cap, res, prix(dernier, "yes_bid"), prix(dernier, "yes_ask"), vol]


def collecter():
    fait = pd.read_csv(CACHE) if CACHE.exists() else pd.DataFrame(columns=COLS)
    deja = set(fait["ticker"])
    with httpx.Client(timeout=60) as client:
        tous = marches(client)
        # journées entières dans un ordre tiré au sort (graine fixe) : un téléchargement interrompu reste un
        # échantillon sans biais de la période
        jours = sorted({v[2] for v in tous.values()})
        rang = dict(zip(jours, np.random.default_rng(1).permutation(len(jours))))
        reste = sorted((t for t in tous if t not in deja), key=lambda t: (rang[tous[t][2]], t))
        print(f"{len(tous)} contrats réglés, {len(reste)} à télécharger", flush=True)
        lignes = []
        with ThreadPoolExecutor(4) as pool:
            for i, ligne in enumerate(pool.map(lambda t: cote(client, t, tous[t]), reste), 1):
                lignes.append(ligne)
                if i % 120 == 0 or i == len(reste):
                    fait = pd.concat([fait, pd.DataFrame(lignes, columns=COLS)], ignore_index=True) if len(fait) else pd.DataFrame(lignes, columns=COLS)
                    lignes = []
                    fait.to_csv(CACHE, index=False)
                    print(i, flush=True)
    return fait


def intervalle(valeurs, jours, stat, n=2000):
    """Bootstrap par blocs d'une semaine (les quatre villes d'une même semaine restent ensemble)."""
    rng = np.random.default_rng(0)
    semaines = pd.to_datetime(pd.Series(jours)).dt.to_period("W").astype(str)
    blocs = [np.array(v) for v in pd.Series(np.arange(len(jours))).groupby(semaines.values).apply(list)]
    tir = [stat(valeurs[np.concatenate([blocs[i] for i in rng.integers(0, len(blocs), len(blocs))])]) for _ in range(n)]
    return [float(x) for x in np.percentile(tir, [2.5, 97.5])]


def analyser(q, lead="lead1", cout=0.0):
    """cout : supplément payé par contrat au-dessus du cours affiché (la décision reste prise au cours affiché)."""
    modele = {}
    for _, st, *_ in ms.MARKETS.values():
        df = ms.table(st, lead)
        r = rolling(df, ms.WINDOW, SPLIT, df.index.max())
        modele.update({(st, str(d.date())): (mu, sd * ms.ELARGI) for d, mu, sd in zip(r.index, r["mu"], r["sd"])})
    nan = lambda x: None if pd.isna(x) else float(x)
    scores, paris = [], {"moteur": [], "melange": []}
    for (st, jour), g in q.groupby(["station", "jour"]):
        if (st, jour) not in modele or len(g) != 6 or (g["resultat"] == "yes").sum() != 1 or g[["bid", "ask"]].isna().any().any():
            continue
        mu, sd = modele[st, jour]
        p = np.array([contract_prob(mu, sd, nan(f), nan(c)) for f, c in zip(g["floor"], g["cap"])])
        milieu = ((g["bid"] + g["ask"]) / 2).to_numpy()
        m = milieu / milieu.sum()
        hit = (g["resultat"] == "yes").to_numpy()
        scores.append((jour, ((p - hit) ** 2).sum(), ((m - hit) ** 2).sum(), (((p + m) / 2 - hit) ** 2).sum()))
        for nom, probas in (("moteur", p), ("melange", (p + milieu) / 2)):
            for x, h, bid, ask, vol in zip(probas, hit, g["bid"], g["ask"], g["volume"]):
                s = signal(x, bid, ask)
                if s and vol >= VOLUME_MIN:
                    prix = min((ask if s["cote"] == "OUI" else 1 - bid) + cout, 1.0)
                    paris[nom].append((jour, 100 * (float(h == (s["cote"] == "OUI")) - prix - fee(prix)), 100 * prix,
                                       float(h == (s["cote"] == "OUI"))))
    s = pd.DataFrame(scores, columns=["jour", "moteur", "marche", "melange"])
    res = {"du": s["jour"].min(), "au": s["jour"].max(), "ville_jours": len(s),
           "decision": "veille à 23h UTC", "brier": {k: float(s[k].mean()) for k in ("moteur", "marche", "melange")}}
    res["ecart_moteur_marche_ic95"] = intervalle((s["moteur"] - s["marche"]).to_numpy(), s["jour"].tolist(), np.mean)
    res["ecart_melange_marche_ic95"] = intervalle((s["melange"] - s["marche"]).to_numpy(), s["jour"].tolist(), np.mean)
    for nom, l in paris.items():
        d = pd.DataFrame(l, columns=["jour", "gain", "mise", "gagne"])
        a = d[["gain", "mise"]].to_numpy()
        res[f"regle_{nom}"] = {"positions": len(d), "reussite": float(d["gagne"].mean()) if len(d) else None,
                               "gain": float(d["gain"].sum()), "engage": float(d["mise"].sum()),
                               "rendement": float(d["gain"].sum() / d["mise"].sum()) if len(d) else None,
                               "rendement_ic95": intervalle(a, d["jour"].tolist(), lambda v: v[:, 0].sum() / v[:, 1].sum()) if len(d) else None}
    return res


def variantes(q):
    """Sensibilité : coût d'exécution, et prévisions plus anciennes (48 h), sûrement publiées à l'heure de la décision.

    La prévision « à 24 h » d'Open-Meteo est datée de son calcul, pas de sa publication quelques heures plus tard :
    une partie de ses valeurs n'était peut-être pas encore disponible la veille à 23h UTC."""
    res = analyser(q)
    out = {}
    for nom, args in (("cout_1_cent", {"cout": 0.01}), ("cout_3_cents", {"cout": 0.03}), ("previsions_48h", {"lead": "lead2"})):
        r = analyser(q, **args)
        out[nom] = {"brier_moteur": r["brier"]["moteur"], "brier_marche": r["brier"]["marche"],
                    **{k: r["regle_moteur"][k] for k in ("positions", "rendement", "rendement_ic95")}}
    res["variantes"] = out
    return res


def main():
    res = variantes(collecter())
    (RESULTS / "backtest_marche.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()

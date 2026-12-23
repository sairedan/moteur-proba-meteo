"""Stations de règlement des contrats Kalshi « highest temperature » : relevés officiels et recalibration.

Les contrats se règlent sur le rapport climatologique officiel (CLI) d'une station précise : Central Park pour
New York, DFW pour Dallas. Vérité terrain = champ « high » du CLI (archive IEM), qui capte les pics entre deux relevés.
Recalibration : EMOS sur les 45 derniers jours connus (fenêtre choisie dans rolling.py), testée depuis juillet 2025.
Usage : python market_stations.py   -> data/obs_cli.csv, results/market_params.json, results/market_scores.csv
"""
import json
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import httpx
import numpy as np
import pandas as pd

import fetch_forecasts
from config import CITIES, DATA, MODELS, RESULTS
from engine import bot_mu_sigma, brier_buckets, buckets, coverage_80, crps_normal, fit_emos, normal_bucket_probs
from rolling import SPLIT, rolling

# nom : (série Kalshi, station CLI, lat, lon, fuseau)
MARKETS = {
    "New York (Central Park)": ("KXHIGHNY", "KNYC", 40.7789, -73.9692, "America/New_York"),
    "Miami (aéroport)": ("KXHIGHMIA", "KMIA", 25.7959, -80.2870, "America/New_York"),
    "Dallas (DFW)": ("KXHIGHTDAL", "KDFW", 32.8998, -97.0403, "America/Chicago"),
    "Seattle (SeaTac)": ("KXHIGHTSEA", "KSEA", 47.4502, -122.3088, "America/Los_Angeles"),
}
WINDOW = 45
# Sur 45 jours, l'incertitude apprise est trop étroite. Facteur choisi le 23/12/2026 sur mars 2024 - juin 2025
# (avant la période de test) pour que l'intervalle à 80 % contienne 80 % des relevés ; appliqué en ligne.
ELARGI = 1.13
CITIES.update({v[1]: (v[1], v[2], v[3], v[4], "F") for v in MARKETS.values()})


def fetch_cli():
    rows = []
    with httpx.Client(timeout=60) as c:
        for _, st, *_ in MARKETS.values():
            for year in range(2024, pd.Timestamp.now().year + 1):
                r = c.get("https://mesonet.agron.iastate.edu/json/cli.py", params={"station": st, "year": year})
                r.raise_for_status()
                rows += [(st, d["valid"], d["high"]) for d in r.json()["results"]]
    df = pd.DataFrame(rows, columns=["station", "date", "high"])
    df["high"] = pd.to_numeric(df["high"], errors="coerce")
    df = df.dropna().drop_duplicates(["station", "date"])
    df.to_csv(DATA / "obs_cli.csv", index=False)
    return df


def table(st, lead="lead1"):
    obs = pd.read_csv(DATA / "obs_cli.csv", parse_dates=["date"])
    df = pd.DataFrame({"y": obs[obs["station"] == st].set_index("date")["high"]})
    for m in MODELS:
        f = pd.read_csv(DATA / "fc" / f"{st}_{m}.csv", parse_dates=["date"]).drop_duplicates("date").set_index("date")
        df[m] = pd.to_numeric(f[lead], errors="coerce")
    df = df.dropna().sort_index()
    df["mu"], df["sd"] = zip(*[bot_mu_sigma(r[list(MODELS)], "F") for _, r in df.iterrows()])
    return df[["y", "mu", "sd"]]


def job(args):
    st, lead = args
    df = table(st, lead)
    r = rolling(df, WINDOW, SPLIT, df.index.max())
    raw = df.loc[r.index]
    out = []
    for name, mu, sd in (("bot brut", raw["mu"], raw["sd"]), ("EMOS glissant", r["mu"], r["sd"]),
                         ("EMOS glissant élargi", r["mu"], r["sd"] * ELARGI)):
        b = []
        for m, s, y in zip(mu, sd, r["y"]):
            e = buckets("F", min(m - 5 * s, y - 4), max(m + 5 * s, y + 4))
            b.append(brier_buckets(normal_bucket_probs(m, s, e, 2.0), e, 2.0, y))
        out.append((st, lead, name, len(r), np.mean(b), crps_normal(mu, sd, r["y"]).mean(),
                    (r["y"] - mu).mean(), coverage_80(mu, sd, r["y"])))
    last = df.iloc[-WINDOW:]
    return out, st, lead, [float(x) for x in fit_emos(last["mu"], last["sd"], last["y"])], str(df.index.max().date())


def main():
    fetch_cli()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch_forecasts.fetch_city, [v[1] for v in MARKETS.values()]))
    jobs = [(v[1], lead) for v in MARKETS.values() for lead in ("lead1", "lead2")]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(job, jobs))
    cols = ["station", "lead", "méthode", "jours", "brier", "crps", "biais", "couverture_80"]
    sc = pd.DataFrame([x for r in res for x in r[0]], columns=cols).round(3)
    sc.to_csv(RESULTS / "market_scores.csv", index=False)
    par = {}
    for _, st, lead, p, last in res:
        par.setdefault(st, {})[lead] = p
        par[st]["dernier_jour"] = last
    (RESULTS / "market_params.json").write_text(json.dumps(par, indent=1))
    print(sc.to_string(index=False)); print({k: v["dernier_jour"] for k, v in par.items()})


def refresh():
    """Reprend les derniers jours (le trimestre en cours) puis recalibre."""
    fetch_forecasts.END = str((pd.Timestamp.now() - pd.Timedelta(days=1)).date())
    for v in MARKETS.values():
        for m in MODELS:
            p = DATA / "fc" / f"{v[1]}_{m}.csv"
            d = pd.read_csv(p)
            d[d["chunk"] != d["chunk"].max()].to_csv(p, index=False)
    main()


if __name__ == "__main__":
    main()

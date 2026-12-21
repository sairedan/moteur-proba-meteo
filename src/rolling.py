"""EMOS à fenêtre glissante : la correction est réapprise chaque semaine sur les derniers jours connus.

Motivation : le biais des modèles dérive (JFK : +2,0 °F en apprentissage, +0,3 °F en test), une correction figée
devient alors nuisible. Méthode ajoutée APRÈS un premier passage sur la période de test ; la longueur de fenêtre,
commune à toutes les villes, est choisie sur la période d'apprentissage uniquement.
Pas de fuite : pour prévoir le jour J, seules les observations jusqu'à J-2 sont utilisées.
Sorties : data/rolling_<lead>.csv (city, date, mu, sd), results/rolling_<lead>.json (fenêtre, derniers paramètres)
Usage : python rolling.py lead1|lead2
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from config import CITIES, DATA, MODELS, RESULTS
from engine import bot_mu_sigma, crps_normal, emos_mu_sigma, fit_emos

SPLIT = pd.Timestamp("2025-07-01")
WINDOWS = [45, 90, 180]
STEP = 7


def table(city, lead):
    obs = pd.read_csv(DATA / "obs_tmax.csv", parse_dates=["date"])
    df = pd.DataFrame({"y": obs[obs["city"] == city].set_index("date")["tmax"]})
    for m in MODELS:
        f = pd.read_csv(DATA / "fc" / f"{city}_{m}.csv", parse_dates=["date"]).drop_duplicates("date").set_index("date")
        df[m] = pd.to_numeric(f[lead], errors="coerce")
    df = df.dropna()
    ms = [bot_mu_sigma(r, CITIES[city][4]) for _, r in df.iterrows()]
    df["mu"], df["sd"] = zip(*ms)
    return df[["y", "mu", "sd"]]


def rolling(df, window, start, end):
    out = []
    for d0 in pd.date_range(start, end, freq=f"{STEP}D"):
        past = df[(df.index <= d0 - pd.Timedelta(days=2)) & (df.index > d0 - pd.Timedelta(days=2 + window))]
        todo = df[(df.index >= d0) & (df.index < d0 + pd.Timedelta(days=STEP)) & (df.index <= end)]
        if len(past) < window * 0.7 or not len(todo):
            continue
        mu, sd = emos_mu_sigma(fit_emos(past["mu"], past["sd"], past["y"]), todo["mu"], todo["sd"])
        out.append(pd.DataFrame({"mu": mu, "sd": sd, "y": todo["y"]}))
    return pd.concat(out)


def job(args):
    city, lead, window, phase = args
    df = table(city, lead)
    if phase == "choix":  # même période pour toutes les fenêtres, entièrement avant le test
        r = rolling(df, window, pd.Timestamp("2024-09-01"), SPLIT - pd.Timedelta(days=1))
        return city, window, float(crps_normal(r["mu"], r["sd"], r["y"]).mean() / df["y"].std())
    r = rolling(df, window, SPLIT, df.index.max()).assign(city=city)
    last = df.iloc[-window:]
    return r, city, [float(x) for x in fit_emos(last["mu"], last["sd"], last["y"])]


def main(lead):
    with ProcessPoolExecutor(6) as ex:
        sel = pd.DataFrame(ex.map(job, [(c, lead, w, "choix") for c in CITIES for w in WINDOWS]),
                           columns=["city", "window", "crps"])
        score = sel.groupby("window")["crps"].mean()
        best = int(score.idxmin())
        print("CRPS relatif sur l'apprentissage :", score.round(4).to_dict(), "-> fenêtre", best)
        res = list(ex.map(job, [(c, lead, best, "test") for c in CITIES]))
    pd.concat([r[0] for r in res]).rename_axis("date").reset_index()[["city", "date", "mu", "sd"]].to_csv(
        DATA / f"rolling_{lead}.csv", index=False)
    (RESULTS / f"rolling_{lead}.json").write_text(json.dumps({"fenetre": best, "params": {r[1]: r[2] for r in res}}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])

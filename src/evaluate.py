"""Évaluation hors échantillon du moteur de probabilités.

Apprentissage : jours < 2025-07-01 (climatologie et paramètres EMOS) ; test : jours >= 2025-07-01.
Scores sur la période de test, par ville et au total :
  Brier multi-tranches (plus bas = mieux), CRPS (en degrés), erreur absolue de la moyenne,
  calibration : courbe de fiabilité sur toutes les probabilités de tranche.
Intervalles de confiance : bootstrap par blocs de 7 jours sur l'écart de score entre deux méthodes.
Usage : python evaluate.py [lead1|lead2]
Sorties : results/scores_<lead>.csv, results/reliability_<lead>.png, results/brier_by_city_<lead>.png,
          results/emos_params_<lead>.json
"""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from config import BUCKET, CITIES, DATA, MODELS, RESULTS
from engine import (bot_mu_sigma, brier_buckets, buckets, coverage_80, crps_empirical, crps_normal, emos_mu_sigma,
                    empirical_bucket_probs, fit_emos, normal_bucket_probs)

SPLIT = pd.Timestamp("2025-07-01")
METHODS = ["climatologie", "bot brut", "EMOS", "EMOS glissant"]
COLORS = ["#999999", "#d95f02", "#1b9e77", "#7570b3"]


def load(city, lead):
    obs = pd.read_csv(DATA / "obs_tmax.csv", parse_dates=["date"])
    obs = obs[obs["city"] == city].set_index("date")["tmax"]
    cols = {}
    for m in MODELS:
        p = DATA / "fc" / f"{city}_{m}.csv"
        if p.exists():
            f = pd.read_csv(p, parse_dates=["date"]).drop_duplicates("date").set_index("date")
            cols[m] = pd.to_numeric(f[lead], errors="coerce")
    df = pd.DataFrame(cols)
    df["y"] = obs
    return df.dropna(subset=["y"]), obs


def climo_sample(obs, day):
    tr = obs[obs.index < SPLIT]
    doy = tr.index.day_of_year
    d = abs(doy - day.day_of_year)
    return tr[np.minimum(d, 366 - d) <= 15].values


def bootstrap_diff(a, b, dates, n=2000, seed=0):
    rng = np.random.default_rng(seed)
    blocks = pd.Series(np.arange(len(dates)), index=dates).groupby(pd.Index(dates).to_period("W")).apply(list).values
    diffs = []
    for _ in range(n):
        idx = np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), len(blocks))])
        diffs.append(np.mean(a[idx] - b[idx]))
    return np.percentile(diffs, [2.5, 97.5])


def main(lead="lead1"):
    RESULTS.mkdir(exist_ok=True)
    rows, rel, params, per_day = [], {m: [] for m in METHODS}, {}, []
    for city, (st, lat, lon, tz, unit) in CITIES.items():
        df, obs = load(city, lead)
        models = [m for m in MODELS if m in df and df[m].notna().sum() > 100]
        if not models:
            print(f"  {city}: pas de prévisions")
            continue
        ms = df.apply(lambda r: pd.Series(bot_mu_sigma(r[models], unit), index=["mu", "sd"]), axis=1)
        df = df.join(ms).dropna(subset=["mu", *models])
        train, test = df[df.index < SPLIT], df[df.index >= SPLIT]
        if len(models) < len(MODELS):
            print(f"  {city}: modèles manquants, {models}")
        if len(train) < 60 or len(test) < 30:
            print(f"  {city}: trop peu de jours ({len(train)} / {len(test)})")
            continue
        roll = pd.read_csv(DATA / f"rolling_{lead}.csv", parse_dates=["date"])
        roll = roll[roll["city"] == city].set_index("date")
        test = test[test.index.isin(roll.index)]  # mêmes jours pour toutes les méthodes
        p = fit_emos(train["mu"], train["sd"], train["y"])
        params[city] = [round(float(x), 3) for x in p]
        w = BUCKET[unit]
        sc = {m: {"brier": [], "crps": [], "mae": [], "in80": []} for m in METHODS}
        for day, r in test.iterrows():
            y = r["y"]
            edges = buckets(unit, min(y, r["mu"]) - 25, max(y, r["mu"]) + 25)
            sample = climo_sample(obs, day)
            mu_e, sd_e = emos_mu_sigma(p, r["mu"], r["sd"])
            mu_g, sd_g = roll.at[day, "mu"], roll.at[day, "sd"]
            dists = {
                "climatologie": (empirical_bucket_probs(sample, edges, w), crps_empirical(sample, y), np.mean(sample)),
                "bot brut": (normal_bucket_probs(r["mu"], r["sd"], edges, w), crps_normal(r["mu"], r["sd"], y), r["mu"]),
                "EMOS": (normal_bucket_probs(mu_e, sd_e, edges, w), crps_normal(mu_e, sd_e, y), mu_e),
                "EMOS glissant": (normal_bucket_probs(mu_g, sd_g, edges, w), crps_normal(mu_g, sd_g, y), mu_g),
            }
            hit = (y >= edges) & (y <= edges + w - 1)
            for m, (mm, ss) in {"bot brut": (r["mu"], r["sd"]), "EMOS": (mu_e, sd_e), "EMOS glissant": (mu_g, sd_g)}.items():
                sc[m]["in80"].append(coverage_80(mm, ss, y))
            for m, (pr, crps, mean) in dists.items():
                sc[m]["brier"].append(brier_buckets(pr, edges, w, y))
                sc[m]["crps"].append(float(crps))
                sc[m]["mae"].append(abs(mean - y))
                keep = pr > 0.005
                rel[m].extend(zip(pr[keep], hit[keep]))
        dates = test.index
        for m in METHODS:
            row = {"ville": city, "méthode": m, "jours_test": len(test),
                   "brier": np.mean(sc[m]["brier"]), "crps": np.mean(sc[m]["crps"]), "mae": np.mean(sc[m]["mae"])}
            if m != "climatologie":
                lo, hi = bootstrap_diff(np.array(sc[m]["brier"]), np.array(sc["climatologie"]["brier"]), dates)
                row["écart_brier_vs_clim_IC95"] = f"[{lo:+.3f} ; {hi:+.3f}]"
                row["couverture_80"] = np.mean(sc[m]["in80"])
            if m.startswith("EMOS"):
                lo, hi = bootstrap_diff(np.array(sc[m]["brier"]), np.array(sc["bot brut"]["brier"]), dates)
                row["écart_brier_vs_bot_IC95"] = f"[{lo:+.3f} ; {hi:+.3f}]"
            rows.append(row)
        print(f"  {city}: {len(train)} jours d'apprentissage, {len(test)} de test, modèles {', '.join(models)}",
              flush=True)

    res = pd.DataFrame(rows)
    res.to_csv(RESULTS / f"scores_{lead}.csv", index=False)
    (RESULTS / f"emos_params_{lead}.json").write_text(json.dumps(params, indent=1))
    # une seule station new-yorkaise dans la moyenne (LaGuardia), sinon New York compterait double
    tot = res[res["ville"] != "NYC_JFK"].groupby("méthode")[["brier", "crps", "mae", "couverture_80"]].mean().reindex(METHODS)
    print("\nMoyenne sur les villes (test) :")
    print(tot.round(3).to_string())

    # courbe de fiabilité
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    bins = np.linspace(0, 1, 11)
    for m, color in zip(METHODS, COLORS):
        a = np.array(rel[m], dtype=float)
        if not len(a):
            continue
        idx = np.minimum(np.digitize(a[:, 0], bins) - 1, 9)
        ece = sum((idx == i).mean() * abs(a[idx == i, 0].mean() - a[idx == i, 1].mean()) for i in range(10) if (idx == i).any())
        print(f"Fiabilité {m} : écart moyen {ece:.3f} ; par classe " + ", ".join(
            f"{a[idx == i, 0].mean():.2f}->{a[idx == i, 1].mean():.2f} (n={(idx == i).sum()})" for i in range(10) if (idx == i).sum() > 30))
        x = [a[idx == i, 0].mean() for i in range(10) if (idx == i).sum() > 30]
        y = [a[idx == i, 1].mean() for i in range(10) if (idx == i).sum() > 30]
        ax.plot(x, y, "o-", color=color, label=m)
    ax.plot([0, 1], [0, 1], "k:", lw=1)
    ax.set_xlabel("Probabilité annoncée pour la tranche")
    ax.set_ylabel("Fréquence observée")
    ax.set_title(f"Fiabilité hors échantillon ({lead})")
    ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS / f"reliability_{lead}.png", dpi=150)

    # Brier par ville
    piv = res.pivot(index="ville", columns="méthode", values="brier")[METHODS]
    ax = piv.plot.bar(figsize=(9, 4), color=COLORS)
    ax.set_ylabel("Brier (plus bas = mieux)")
    ax.set_title(f"Brier par ville, période de test ({lead})")
    ax.legend(loc="upper left", bbox_to_anchor=(1, 1))
    plt.tight_layout()
    plt.savefig(RESULTS / f"brier_by_city_{lead}.png", dpi=150)
    return res


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "lead1")

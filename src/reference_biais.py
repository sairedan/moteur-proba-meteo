"""Références simples face à l'EMOS : corriger seulement le biais moyen des modèles.

Mêmes villes (10, New York = LaGuardia), mêmes jours de test et même score que evaluate.py, à J-1.
  glissante : biais et écart-type des erreurs sur les 45 derniers jours connus (jusqu'à J-2)
  figée     : biais et écart-type appris avant juillet 2025
Usage : python reference_biais.py   -> results/reference_biais.json
"""
import json

import numpy as np
import pandas as pd

from config import BUCKET, CITIES, DATA, RESULTS
from engine import brier_buckets, buckets, normal_bucket_probs
from rolling import SPLIT, table

FENETRE = 45


def main():
    jours = pd.read_csv(DATA / "rolling_lead1.csv", parse_dates=["date"])
    scores = {"glissante_45j": [], "figee": []}
    for city in CITIES:
        if city == "NYC_JFK" or city.startswith("K"):
            continue
        df, w, unite = table(city, "lead1"), BUCKET[CITIES[city][4]], CITIES[city][4]
        err = df["y"] - df["mu"]
        appris = err[err.index < SPLIT]
        test = df[(df.index >= SPLIT) & df.index.isin(jours[jours["city"] == city]["date"])]
        ville = {k: [] for k in scores}
        for day, r in test.iterrows():
            recent = err[(err.index <= day - pd.Timedelta(days=2)) & (err.index > day - pd.Timedelta(days=2 + FENETRE))]
            edges = buckets(unite, min(r["y"], r["mu"]) - 25, max(r["y"], r["mu"]) + 25)
            for nom, e in (("glissante_45j", recent), ("figee", appris)):
                probs = normal_bucket_probs(r["mu"] + e.mean(), max(e.std(), 0.5), edges, w)
                ville[nom].append(brier_buckets(probs, edges, w, r["y"]))
        for k in scores:
            scores[k].append(np.mean(ville[k]))
    res = {k: round(float(np.mean(v)), 3) for k, v in scores.items()}
    (RESULTS / "reference_biais.json").write_text(json.dumps(res, indent=1))
    print(res)


if __name__ == "__main__":
    main()

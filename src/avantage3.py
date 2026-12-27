"""Troisième essai : le jour même à 14h locales, selon results/avantage3_protocole.md (fixé avant les prix).

data/releves_13h.csv : maximum des relevés METAR avant 13h locales. data/kalshi_14h.csv : cours à 14h locales.
Usage : python avantage3.py [mise_au_point|test]
"""
import json
import sys
from math import erf, sqrt

import numpy as np
import pandas as pd

from avantage import COUPURE, pool
from avantage2 import resume
from config import DATA, RESULTS
from signals import VOLUME_MIN, fee, signal


def charger():
    d = pd.read_csv(DATA / "releves_13h.csv").merge(pd.read_csv(DATA / "nbm_12h.csv"), on=["station", "jour"])
    obs = pd.read_csv(DATA / "obs_cli.csv").rename(columns={"date": "jour", "high": "final"})
    d = d.merge(obs, on=["station", "jour"], how="left")
    q = pd.read_csv(DATA / "kalshi_14h.csv")
    mk = {c: g for c, g in q.groupby(["station", "jour"])
          if len(g) == 6 and (g["resultat"] == "yes").sum() == 1 and not g[["bid", "ask"]].isna().any().any()}
    return d, mk


def apprendre(d):
    coef = {}
    for st, g in d[(d["jour"] < COUPURE)].dropna().groupby("station"):
        x, y = g["txn"] - g["maxi"], g["final"] - g["maxi"]
        b, a = np.polyfit(x, y, 1)
        coef[st] = (float(a), float(b), float(np.sqrt(((y - a - b * x) ** 2).mean())))
    return coef


def probas(g, mu, sd, plancher):
    """Loi normale coupée : le maximum final (entier) ne peut pas être sous le maximum déjà relevé."""
    cdf = lambda v: 0.5 * (1 + erf((v - mu) / (sd * sqrt(2))))
    bas = round(plancher) - 0.5
    reste = max(1 - cdf(bas), 1e-9)
    p = []
    for f, c in zip(g["floor"], g["cap"]):
        if pd.notna(f) and pd.notna(c):
            lo, hi = f - 0.5, c + 0.5
        elif pd.notna(f):
            lo, hi = f + 0.5, 1e9
        else:
            lo, hi = -1e9, c - 0.5
        p.append(max(cdf(max(hi, bas)) - cdf(max(lo, bas)), 0.0) / reste)
    p = np.array(p)
    return p / p.sum() if p.sum() > 0 else np.full(6, 1 / 6)


def evaluer(cles, mk, info, coef, w=None, seuil=0.08, cout=0.0):
    scores, paris = [], []
    for c in cles:
        st, jour = c
        g = mk[c]
        a, b, sd = coef[st]
        maxi, txn = info[c]
        p = probas(g, maxi + a + b * (txn - maxi), max(sd, 0.6), maxi)
        mil = ((g["bid"] + g["ask"]) / 2).to_numpy()
        m = mil / mil.sum()
        if w is not None:
            p = pool(p, m, w)
        hit = (g["resultat"] == "yes").to_numpy()
        scores.append((jour, ((p - hit) ** 2).sum(), ((m - hit) ** 2).sum()))
        for x, h, bid, ask, vol in zip(p, hit, g["bid"], g["ask"], g["volume"]):
            s = signal(x, bid, ask, seuil)
            if s and vol >= VOLUME_MIN:
                prix = min((ask if s["cote"] == "OUI" else 1 - bid) + cout, 1.0)
                gagne = float(h == (s["cote"] == "OUI"))
                paris.append((jour, 100 * (gagne - prix - fee(prix)), 100 * prix, gagne))
    return (pd.DataFrame(scores, columns=["jour", "modele", "marche"]),
            pd.DataFrame(paris, columns=["jour", "gain", "mise", "gagne"]))


def main(phase):
    d, mk = charger()
    coef = apprendre(d)
    info = {(r.station, r.jour): (r.maxi, r.txn) for r in d.itertuples()}
    tune = sorted(c for c in mk if c in info and c[1] < COUPURE)
    test = sorted(c for c in mk if c in info and c[1] >= COUPURE)
    ws = {w: evaluer(tune, mk, info, coef, w)[0]["modele"].mean() for w in np.arange(0, 1.01, 0.1).round(1)}
    w = float(min(ws, key=ws.get))
    cands = {"J1": None, "J2": w}
    mise = {n: resume(*evaluer(tune, mk, info, coef, v)) for n, v in cands.items()}
    final = min(mise, key=lambda n: mise[n]["brier_modele"])
    seuils = {x: resume(*evaluer(tune, mk, info, coef, cands[final], x)) for x in (0.05, 0.08, 0.12)}
    seuil = max(seuils, key=lambda x: seuils[x]["rendement"] if seuils[x]["rendement"] is not None else -9)
    out = {"mise_au_point": mise, "seuils": {str(a): b for a, b in seuils.items()},
           "retenu": {"candidat": final, "coef": coef, "w": cands[final], "seuil": seuil}}
    if phase == "test":
        out["test"] = resume(*evaluer(test, mk, info, coef, cands[final], seuil), ic=True)
        out["test_1_centime"] = resume(*evaluer(test, mk, info, coef, cands[final], seuil, 0.01), ic=True)
        ok = out["test"].get("rendement_ic95", [-1])[0] > 0 and (out["test_1_centime"]["rendement"] or -1) > 0
        out["verdict"] = "avantage" if ok else "pas d'avantage démontré"
    print(json.dumps(out, indent=1, ensure_ascii=False))
    (RESULTS / f"avantage3_{phase}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "mise_au_point")

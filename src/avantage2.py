"""Second essai : pari à l'ouverture des marchés, selon results/avantage2_protocole.md (fixé avant les prix).

data/kalshi_ouverture.csv : cours Kalshi la veille à 17h UTC. data/nbm_12h.csv : bulletin NBM de 12h UTC la veille (13h UTC avant mai 2026, ancien horaire du NBM).
Usage : python avantage2.py [mise_au_point|test]
"""
import json
import sys

import numpy as np
import pandas as pd

from avantage import COUPURE, pool, probas
from backtest_marche import intervalle
from config import DATA, RESULTS
from signals import VOLUME_MIN, fee, signal


def charger():
    q = pd.read_csv(DATA / "kalshi_ouverture.csv")
    nbm = pd.read_csv(DATA / "nbm_12h.csv").set_index(["station", "jour"])
    obs = pd.read_csv(DATA / "obs_cli.csv").set_index(["station", "date"])["high"]
    mk = {c: g for c, g in q.groupby(["station", "jour"])
          if len(g) == 6 and (g["resultat"] == "yes").sum() == 1 and not g[["bid", "ask"]].isna().any().any() and c in nbm.index}
    return mk, nbm, obs


def evaluer(cles, mk, nbm, biais, k, w=None, seuil=0.08, cout=0.0):
    scores, paris = [], []
    for st, jour in cles:
        g = mk[st, jour]
        p = probas(g, nbm.at[(st, jour), "txn"] + biais[st], max(nbm.at[(st, jour), "xnd"], 1.0) * k)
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


def resume(s, d, ic=False):
    r = {"ville_jours": len(s), "brier_modele": round(s["modele"].mean(), 4), "brier_marche": round(s["marche"].mean(), 4),
         "positions": len(d), "reussite": round(d["gagne"].mean(), 3) if len(d) else None,
         "rendement": round(d["gain"].sum() / d["mise"].sum(), 4) if len(d) else None}
    if ic:
        r["ecart_brier_ic95"] = [round(x, 4) for x in intervalle((s["modele"] - s["marche"]).to_numpy(), s["jour"].tolist(), np.mean)]
        if len(d):
            a = d[["gain", "mise"]].to_numpy()
            r["rendement_ic95"] = [round(x, 4) for x in intervalle(a, d["jour"].tolist(), lambda v: v[:, 0].sum() / v[:, 1].sum())]
    return r


def main(phase):
    mk, nbm, obs = charger()
    tune = sorted(c for c in mk if c[1] < COUPURE)
    test = sorted(c for c in mk if c[1] >= COUPURE)
    e = pd.DataFrame([(st, obs.get((st, j), np.nan) - r["txn"]) for (st, j), r in nbm.iterrows() if j < COUPURE], columns=["st", "e"])
    biais = e.groupby("st")["e"].mean().to_dict()
    ks = {k: evaluer(tune, mk, nbm, biais, k)[0]["modele"].mean() for k in (0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.6, 1.8)}
    k = min(ks, key=ks.get)
    ws = {w: evaluer(tune, mk, nbm, biais, k, w)[0]["modele"].mean() for w in np.arange(0, 1.01, 0.1).round(1)}
    w = float(min(ws, key=ws.get))
    cands = {"N1": None, "N2": w}
    mise = {n: resume(*evaluer(tune, mk, nbm, biais, k, v)) for n, v in cands.items()}
    final = min(mise, key=lambda n: mise[n]["brier_modele"])
    seuils = {x: resume(*evaluer(tune, mk, nbm, biais, k, cands[final], x)) for x in (0.05, 0.08, 0.12)}
    seuil = max(seuils, key=lambda x: seuils[x]["rendement"] if seuils[x]["rendement"] is not None else -9)
    out = {"mise_au_point": mise, "seuils": {str(a): b for a, b in seuils.items()},
           "retenu": {"candidat": final, "biais": biais, "k": k, "w": cands[final], "seuil": seuil}}
    if phase == "test":
        out["test"] = resume(*evaluer(test, mk, nbm, biais, k, cands[final], seuil), ic=True)
        out["test_1_centime"] = resume(*evaluer(test, mk, nbm, biais, k, cands[final], seuil, 0.01), ic=True)
        ok = all(out[x].get("rendement_ic95", [-1])[0] > 0 for x in ("test",)) and (out["test_1_centime"]["rendement"] or -1) > 0
        out["verdict"] = "avantage" if ok else "pas d'avantage démontré"
    print(json.dumps(out, indent=1, ensure_ascii=False))
    (RESULTS / f"avantage2_{phase}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "mise_au_point")

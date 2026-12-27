"""Recherche d'un avantage contre Kalshi, selon results/avantage_protocole.md (fixé avant les résultats).

Mise au point avant le 1er avril 2026, test ensuite, lancé une fois. Lecture seule de données publiques.
Usage : python avantage.py [mise_au_point|test]
"""
import json
import sys

import numpy as np
import pandas as pd

import market_stations as ms
from backtest_marche import intervalle
from config import DATA, MODELS, RESULTS
from rolling import SPLIT, rolling
from signals import VOLUME_MIN, contract_prob, fee, signal

COUPURE = "2026-04-01"
TOUS = list(MODELS) + ["ncep_nbm_conus", "gfs_hrrr"]
W = 45


def table(st, lead="lead1"):
    obs = pd.read_csv(DATA / "obs_cli.csv", parse_dates=["date"])
    df = pd.DataFrame({"y": obs[obs["station"] == st].set_index("date")["high"]})
    for m in TOUS:
        f = pd.read_csv(DATA / "fc" / f"{st}_{m}.csv", parse_dates=["date"]).drop_duplicates("date").set_index("date")
        df[m] = pd.to_numeric(f[lead], errors="coerce")
    return df.dropna(subset=["y"]).sort_index()


def regression(x, y, jours):
    """Pour chaque jour : OLS y = a + b·x sur les W derniers jours connus (relevés d'au moins deux jours avant)."""
    out = {}
    s = pd.DataFrame({"x": x, "y": y}).dropna()
    for d in jours:
        past = s[(s.index <= d - pd.Timedelta(days=2)) & (s.index > d - pd.Timedelta(days=2 + W))]
        if len(past) < W * 0.7 or pd.isna(x.get(d)):
            continue
        b, a = np.polyfit(past["x"], past["y"], 1)
        r = past["y"] - (a + b * past["x"])
        out[d] = (a + b * x[d], float(np.sqrt((r**2).mean())))
    return out


def modeles(lead="lead1"):
    """(station, jour) -> {candidat: (mu, sd brut)}."""
    res = {}
    for _, st, *_ in ms.MARKETS.values():
        df = table(st, lead)
        jours = df.index[df.index >= SPLIT]
        base = ms.table(st, lead)
        c0 = rolling(base, ms.WINDOW, SPLIT, base.index.max())
        c1 = regression(df["ncep_nbm_conus"], df["y"], jours)
        c2 = regression(df[TOUS].mean(axis=1, skipna=False), df["y"], jours)
        for d, mu, sd in zip(c0.index, c0["mu"], c0["sd"]):
            res.setdefault((st, str(d.date())), {})["C0"] = (mu, sd * ms.ELARGI)
        for nom, c in (("C1", c1), ("C2", c2)):
            for d, v in c.items():
                res.setdefault((st, str(d.date())), {})[nom] = v
    return res


def marches():
    q = pd.read_csv(DATA / "kalshi_historique.csv")
    out = {}
    for (st, jour), g in q.groupby(["station", "jour"]):
        if len(g) != 6 or (g["resultat"] == "yes").sum() != 1 or g[["bid", "ask"]].isna().any().any():
            continue
        out[st, jour] = g
    return out


def probas(g, mu, sd):
    nan = lambda v: None if pd.isna(v) else float(v)
    p = np.array([contract_prob(mu, sd, nan(f), nan(c)) for f, c in zip(g["floor"], g["cap"])])
    return p / p.sum()


def pool(p, m, w):
    z = np.exp((1 - w) * np.log(np.clip(m, 1e-4, 1)) + w * np.log(np.clip(p, 1e-4, 1)))
    return z / z.sum()


def evaluer(cles, mods, mk, candidat, k=1.0, w=None, seuil=0.08):
    scores, paris = [], []
    for st, jour in cles:
        g = mk[st, jour]
        mu, sd = mods[st, jour][candidat]
        p = probas(g, mu, sd * k)
        mil = ((g["bid"] + g["ask"]) / 2).to_numpy()
        m = mil / mil.sum()
        if w is not None:
            p = pool(p, m, w)
        hit = (g["resultat"] == "yes").to_numpy()
        scores.append((jour, ((p - hit) ** 2).sum(), ((m - hit) ** 2).sum()))
        for x, h, bid, ask, vol in zip(p, hit, g["bid"], g["ask"], g["volume"]):
            s = signal(x, bid, ask, seuil)
            if s and vol >= VOLUME_MIN:
                prix = ask if s["cote"] == "OUI" else 1 - bid
                gagne = float(h == (s["cote"] == "OUI"))
                paris.append((jour, 100 * (gagne - prix - fee(prix)), 100 * prix, gagne))
    s = pd.DataFrame(scores, columns=["jour", "modele", "marche"])
    d = pd.DataFrame(paris, columns=["jour", "gain", "mise", "gagne"])
    return s, d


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
    mods, mk = modeles(), marches()
    cles = sorted(c for c in mk if c in mods and all(k in mods[c] for k in ("C0", "C1", "C2")))
    tune = [c for c in cles if c[1] < COUPURE]
    test = [c for c in cles if c[1] >= COUPURE]
    print(f"mise au point : {len(tune)} ville-jours, test : {len(test)}")
    # 1. facteur d'incertitude k de C1 et C2, choisi en mise au point (Brier)
    choix = {"C0": {"k": 1.0}}
    for c in ("C1", "C2"):
        ks = {k: evaluer(tune, mods, mk, c, k)[0]["modele"].mean() for k in (0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.6)}
        choix[c] = {"k": min(ks, key=ks.get)}
    for c in ("C0", "C1", "C2"):
        s, d = evaluer(tune, mods, mk, c, choix[c]["k"])
        choix[c].update(resume(s, d))
    meilleur = min(("C0", "C1", "C2"), key=lambda c: choix[c]["brier_modele"])
    ws = {w: evaluer(tune, mods, mk, meilleur, choix[meilleur]["k"], w)[0]["modele"].mean() for w in np.arange(0, 1.01, 0.1).round(1)}
    w = float(min(ws, key=ws.get))
    s, d = evaluer(tune, mods, mk, meilleur, choix[meilleur]["k"], w)
    choix["C3"] = {"base": meilleur, "k": choix[meilleur]["k"], "w": w, **resume(s, d)}
    final = min(choix, key=lambda c: choix[c]["brier_modele"])
    cfg = choix[final]
    base = cfg.get("base", final)
    seuils = {}
    for x in (0.05, 0.08, 0.12):
        s, d = evaluer(tune, mods, mk, base, cfg["k"], cfg.get("w"), x)
        seuils[x] = resume(s, d)
    seuil = max(seuils, key=lambda x: seuils[x]["rendement"] if seuils[x]["rendement"] is not None else -9)
    out = {"phase": phase, "mise_au_point": choix, "seuils": {str(k): v for k, v in seuils.items()},
           "retenu": {"candidat": final, "base": base, "k": cfg["k"], "w": cfg.get("w"), "seuil": seuil}}
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if phase == "test":
        s, d = evaluer(test, mods, mk, base, cfg["k"], cfg.get("w"), seuil)
        out["test"] = resume(s, d, ic=True)
        r = out["test"]
        out["verdict"] = ("avantage" if r.get("rendement_ic95") and r["rendement_ic95"][0] > 0 else "pas d'avantage démontré")
        print(json.dumps({"test": out["test"], "verdict": out["verdict"]}, indent=1, ensure_ascii=False))
    (RESULTS / f"avantage_{phase}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "mise_au_point")

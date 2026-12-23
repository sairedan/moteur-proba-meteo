"""Moteur de probabilités : distribution de la température max, probabilités par tranche, scores.

Trois prévisions comparées, toutes calculées sans regarder la période de test :
  climatologie : distribution empirique des relevés de la même ville, ±15 jours autour de la date,
                 années d'apprentissage uniquement
  bot brut     : logique du bot (moyenne pondérée des modèles, incertitude = écart entre modèles, plancher
                 2 °F ≈ 1,1 °C), loi normale
  EMOS         : moyenne = a + b·moyenne pondérée, variance = c + d·écart² ; a, b, c, d appris par ville sur
                 la période d'apprentissage en minimisant le CRPS (méthode standard de recalibration)
Tranches : valeurs entières relevées ; une tranche = {2k, 2k+1} °F ou {k} °C.
"""
import numpy as np
import pandas as pd
from scipy import optimize, stats

from config import BUCKET, MODELS


def buckets(unit, lo, hi):
    w = BUCKET[unit]
    start = np.floor(lo / w) * w
    return np.arange(start, hi + w, w)  # bornes basses ; tranche = [b, b + w - 1] en valeurs entières


def normal_bucket_probs(mu, sigma, edges, w):
    """P(valeur arrondie ∈ tranche) pour une loi normale continue, tranche [b-0,5 ; b+w-0,5]."""
    cdf = stats.norm.cdf
    return cdf((edges + w - 0.5 - mu) / sigma) - cdf((edges - 0.5 - mu) / sigma)


def crps_normal(mu, sigma, y):
    z = (y - mu) / sigma
    return sigma * (z * (2 * stats.norm.cdf(z) - 1) + 2 * stats.norm.pdf(z) - 1 / np.sqrt(np.pi))


def crps_empirical(sample, y):
    s = np.asarray(sample, float)
    return np.mean(np.abs(s - y)) - 0.5 * np.mean(np.abs(s[:, None] - s[None, :]))


def bot_mu_sigma(row, unit):
    vals = {m: row[m] for m in MODELS if m in row and pd.notna(row[m])}
    if not vals:
        return np.nan, np.nan
    w = np.array([MODELS[m] for m in vals])
    v = np.array(list(vals.values()))
    mu = float((w * v).sum() / w.sum())
    floor = 2.0 if unit == "F" else 2.0 * 5 / 9
    sd = float(np.std(v)) if len(v) > 1 else floor * 1.25
    return mu, max(sd, floor)


def fit_emos(mu_raw, spread, y):
    """Paramètres (a, b, c, d) minimisant le CRPS moyen ; c, d >= 0."""
    mu_raw, spread, y = map(np.asarray, (mu_raw, spread, y))

    def loss(p):
        a, b, c, d = p
        sig = np.sqrt(np.maximum(c**2 + d**2 * spread**2, 1e-4))
        return crps_normal(a + b * mu_raw, sig, y).mean()

    res = optimize.minimize(loss, x0=[0.0, 1.0, 1.5, 0.5], method="Nelder-Mead",
                            options={"maxiter": 4000, "xatol": 1e-4, "fatol": 1e-6})
    return res.x


def emos_mu_sigma(p, mu_raw, spread):
    a, b, c, d = p
    return a + b * mu_raw, np.sqrt(np.maximum(c**2 + d**2 * spread**2, 1e-4))


def coverage_80(mu, sigma, y):
    """Couverture de l'intervalle central à 80 % quand le relevé y est arrondi au degré (PIT randomisé, en espérance).

    Une loi parfaite donne 80 %. Comparer l'arrondi à l'intervalle élargi de 0,5 degré surestimait la couverture."""
    mu, sigma, y = map(np.asarray, (mu, sigma, y))
    lo, hi = stats.norm.cdf((y - 0.5 - mu) / sigma), stats.norm.cdf((y + 0.5 - mu) / sigma)
    inside = np.clip(np.minimum(hi, 0.9) - np.maximum(lo, 0.1), 0, None)
    return float(np.mean(inside / np.maximum(hi - lo, 1e-12)))


def brier_buckets(probs, edges, w, y):
    """Score de Brier multi-tranches : somme sur les tranches de (p - 1{y dans la tranche})²."""
    hit = (y >= edges) & (y <= edges + w - 1)
    return float(((probs - hit) ** 2).sum())


def empirical_bucket_probs(sample, edges, w):
    s = np.asarray(sample)
    return np.array([np.mean((s >= e) & (s <= e + w - 1)) for e in edges])

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from engine import (brier_buckets, buckets, coverage_80, crps_empirical, crps_normal, emos_mu_sigma, fit_emos,
                    normal_bucket_probs)


def test_bucket_probs_sum_to_one():
    for unit, w in (("F", 2.0), ("C", 1.0)):
        edges = buckets(unit, 20, 120)
        p = normal_bucket_probs(70.0, 3.0, edges, w)
        assert abs(p.sum() - 1) < 1e-6


def test_crps_normal_matches_sample():
    rng = np.random.default_rng(0)
    s = rng.normal(10, 2, 4000)
    assert abs(crps_normal(10, 2, 11.0) - crps_empirical(s, 11.0)) < 0.03


def test_brier_perfect_forecast_is_zero():
    edges = buckets("C", 0, 30)
    p = (edges == 15).astype(float)
    assert brier_buckets(p, edges, 1.0, 15) == 0


def test_emos_recovers_bias():
    rng = np.random.default_rng(1)
    mu_raw = rng.normal(60, 10, 800)
    spread = rng.uniform(1, 3, 800)
    y = mu_raw + 2.0 + rng.normal(0, 2.0, 800)
    p = fit_emos(mu_raw, spread, y)
    mu, sd = emos_mu_sigma(p, np.array([60.0]), np.array([2.0]))
    assert abs(mu[0] - 62.0) < 0.5
    assert 1.5 < sd[0] < 2.6


def test_coverage_80_loi_parfaite_avec_arrondi():
    rng = np.random.default_rng(0)
    mu, sd = np.zeros(20000), np.full(20000, 1.0)
    y = np.round(rng.normal(mu, sd))
    assert abs(coverage_80(mu, sd, y) - 0.80) < 0.01

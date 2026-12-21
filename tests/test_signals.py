import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from signals import contract_prob, gaps, signal


def test_contracts_sum_to_one():
    ladder = [(None, 47), (47, 48), (49, 50), (51, 52), (53, 54), (54, None)]
    for obs in (None, 50, 60):
        assert abs(sum(contract_prob(51, 2, f, c, obs) for f, c in ladder) - 1) < 1e-6


def test_observed_max_excludes_lower_buckets():
    assert contract_prob(51, 2, 47, 48, observed=50) == 0
    assert contract_prob(51, 2, 49, 50, observed=50) > 0


def test_signal_sides():
    assert signal(0.60, 0.38, 0.40)["cote"] == "OUI"
    assert signal(0.10, 0.38, 0.40)["cote"] == "NON"
    assert signal(0.40, 0.38, 0.40) is None
    assert gaps(0.5, 0.0, 1.0) == (None, None)

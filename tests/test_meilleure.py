import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import meilleure as m
from avantage import pool


def test_fenetre_de_decision():
    t = lambda h: datetime(2026, 12, 28, h, tzinfo=timezone.utc)
    assert m.jour_a_decider(t(21)) == "2026-12-29" and m.jour_a_decider(t(2)) == "2026-12-28"
    assert m.jour_a_decider(t(12)) is None


def test_meme_melange_qu_au_test():
    p, q = np.array([0.1, 0.6, 0.3]), np.array([0.3, 0.3, 0.4])
    assert np.allclose(m.melanger(p, q), pool(p, q, m.W))


def test_recalage_retrouve_un_biais_sans_regarder_l_avenir():
    jours = pd.date_range("2026-10-01", "2026-12-26")
    x = pd.Series(np.linspace(40, 80, len(jours)), index=jours.strftime("%Y-%m-%d"))
    y = pd.Series(x.values + 2, index=jours)
    y.iloc[-1] = 500  # relevé de la veille du jour visé : ne doit pas servir
    a, b, sd = m.recaler(x, y, "2026-12-27")
    assert abs(a + b * 60 - 62) < 1e-6 and sd < 1e-6


def test_position_seulement_au_dela_de_12_points():
    c = [{"ticker": str(i), "contrat": "", "floor": f, "cap": f + 1, "bid": b, "ask": b + 0.02, "volume": 500}
         for i, (f, b) in enumerate([(50, 0.10), (52, 0.60), (54, 0.20)])]
    d = m.decisions(c, 54.5, 1.0)
    assert [x["cote"] for x in d] == ["", "NON", "OUI"]
    assert not any(x["cote"] for x in m.decisions([{**x, "volume": 10} for x in c], 54.5, 1.0))

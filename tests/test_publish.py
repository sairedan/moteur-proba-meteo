import json
import time
from pathlib import Path

import publish_site as ps


ROOT = Path(__file__).resolve().parents[1]


def test_cache_used_when_forecasts_fail(tmp_path, monkeypatch):
    fc = {"X": {"nom": "x", "jours": {}}}
    monkeypatch.setattr(ps, "RESULTS", tmp_path)
    monkeypatch.setattr(ps, "TRACK", tmp_path / "track")
    monkeypatch.setattr(ps, "PUBLIC", tmp_path / "public")
    calls = {"n": 0}

    def ok(client):
        ps.live.STATE["forecasts"], ps.live.STATE["t_prev"] = fc, time.time()

    def refuse(client):
        calls["n"] += 1
        raise RuntimeError("429")

    for name in ("step_observed", "step_markets", "settle_tracks"):
        monkeypatch.setattr(ps.live, name, lambda client: None)
    monkeypatch.setattr(ps.live, "snapshot", lambda: {"ok": True})
    monkeypatch.setattr(ps.live, "step_forecasts", ok)
    ps.main()
    assert json.loads((tmp_path / "previsions_live.json").read_text(encoding="utf-8"))["forecasts"] == fc
    ps.live.STATE["forecasts"] = {}
    monkeypatch.setattr(ps.live, "step_forecasts", refuse)
    ps.main()
    assert calls["n"] == 1 and ps.live.STATE["forecasts"] == fc


def test_chiffres_de_la_page_viennent_des_resultats():
    """Les nombres écrits dans la page doivent être ceux produits par les scripts."""
    page = (ROOT / "src" / "live.html").read_text(encoding="utf-8")
    fr = lambda x, n=3: f"{x:.{n}f}".replace(".", ",")
    ref = json.loads((ROOT / "results" / "reference_biais.json").read_text())
    bt = json.loads((ROOT / "results" / "backtest_marche.json").read_text(encoding="utf-8"))
    for x in (ref["glissante_45j"], bt["brier"]["moteur"], bt["brier"]["marche"], bt["brier"]["melange"]):
        assert fr(x) in page
    for x in (bt["regle_moteur"]["rendement"], bt["variantes"]["cout_1_cent"]["rendement"]):
        assert fr(100 * x, 1) + " %" in page
    assert str(bt["ville_jours"]) + " ville-jours" in page

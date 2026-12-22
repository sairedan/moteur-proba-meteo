import json
import time

import publish_site as ps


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

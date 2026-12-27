import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import live


class FakeClient:
    status_code = 200

    def get(self, url, params=None):
        return self

    def raise_for_status(self):
        pass

    def json(self):
        return {"market": {"result": "yes"}}


def test_journal_records_once_then_settles(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "JOURNAL", tmp_path / "j.csv")
    monkeypatch.setattr(live, "COMPAR", tmp_path / "c.csv")
    monkeypatch.setattr(live, "AVANT_H", 48)
    monkeypatch.setattr(live, "FIN_ANCIENNE", "9999")
    tz = "America/New_York"
    days = [str(datetime.now(ZoneInfo(tz)).date() + timedelta(days=i)) for i in range(2)]
    contract = lambda t: [{"ticker": t, "contrat": "50 à 51 °F", "floor": 50, "cap": 51, "bid": 0.20, "ask": 0.22, "volume": 500}]
    monkeypatch.setitem(live.STATE, "forecasts", {"KNYC": {"nom": "NY", "serie": "S", "tz": tz, "unite": "F",
                        "jours": {d: {"mu": 50.5, "sd": 1.0, "modeles": {}} for d in days}}})
    monkeypatch.setitem(live.STATE, "markets", {"S": {days[0]: contract("JOUR"), days[1]: contract("DEMAIN")}})
    live.update_tracks()
    live.update_tracks()
    rows = live.read_csv(live.JOURNAL)
    assert [r["ticker"] for r in rows] == ["DEMAIN"] and rows[0]["cote"] == "OUI"  # rien le jour même, pas de doublon
    assert [r["ticker"] for r in live.read_csv(live.COMPAR)] == ["DEMAIN"]
    rows[0]["jour"] = "2020-01-01"
    live.write_csv(live.JOURNAL, live.COLS, rows)
    live.settle_tracks(FakeClient())
    r = live.read_csv(live.JOURNAL)[0]
    assert r["resultat"] == "gagné" and abs(float(r["gain"]) - (1 - 0.22 - 0.07 * 0.22 * 0.78)) < 1e-3


def test_ticker_day():
    assert live.ticker_day("KXHIGHNY-26DEC21-B53.5") == "2026-12-21"


def test_bilan_compares_brier():
    row = lambda p, m, res: {"ville": "NY", "jour": "2026-01-01", "proba_moteur": p, "prix_marche": m, "resultat": res}
    b = live.bilan([row(0.8, 0.5, "yes"), row(0.2, 0.5, "no")])
    assert b["soldes"] == 1 and abs(b["moteur"] - 0.08) < 1e-9 and abs(b["marche"] - 0.5) < 1e-9
    assert live.bilan([row(0.8, 0.5, ""), row(0.2, 0.5, "")]) == {"notes": 1, "soldes": 0, "arret": False}


def test_fetch_retries_on_outage(monkeypatch):
    monkeypatch.setattr(live.time, "sleep", lambda s: None)
    codes = iter([503, 429, 200])

    class Flaky(FakeClient):
        def get(self, url, params=None):
            self.status_code = next(codes)
            return self

    assert live.fetch(Flaky(), "x").status_code == 200


def test_critere_d_arret():
    def jour(i, moteur):
        base = {"ville": "NY", "jour": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}"}
        return [{**base, "proba_moteur": moteur, "prix_marche": 0.9, "resultat": "yes"},
                {**base, "proba_moteur": 1 - moteur, "prix_marche": 0.1, "resultat": "no"}]

    mauvais = [r for i in range(100) for r in jour(i, 0.3)]
    assert live.bilan(mauvais)["arret"]
    assert not live.bilan(mauvais[:-2])["arret"]  # 99 ville-jours : trop tôt
    assert not live.bilan([r for i in range(100) for r in jour(i, 0.95)])["arret"]

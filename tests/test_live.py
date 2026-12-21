import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import live


class FakeClient:
    def get(self, url):
        return self

    def json(self):
        return {"market": {"result": "yes"}}


def test_journal_records_once_then_settles(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "JOURNAL", tmp_path / "j.csv")
    tz = "America/New_York"
    days = [str(datetime.now(ZoneInfo(tz)).date() + timedelta(days=i)) for i in range(2)]
    contract = lambda t: [{"ticker": t, "contrat": "50 à 51 °F", "floor": 50, "cap": 51, "bid": 0.20, "ask": 0.22, "volume": 500}]
    monkeypatch.setitem(live.STATE, "forecasts", {"KNYC": {"nom": "NY", "serie": "S", "tz": tz, "unite": "F",
                        "jours": {d: {"mu": 50.5, "sd": 1.0, "modeles": {}} for d in days}}})
    monkeypatch.setitem(live.STATE, "markets", {"S": {days[0]: contract("JOUR"), days[1]: contract("DEMAIN")}})
    live.update_journal()
    live.update_journal()
    rows = live.read_journal()
    assert [r["ticker"] for r in rows] == ["DEMAIN"] and rows[0]["cote"] == "OUI"  # rien le jour même, pas de doublon
    rows[0]["jour"] = "2020-01-01"
    live.write_journal(rows)
    live.settle_journal(FakeClient())
    r = live.read_journal()[0]
    assert r["resultat"] == "gagné" and abs(float(r["gain"]) - (1 - 0.22 - 0.07 * 0.22 * 0.78)) < 1e-3


def test_ticker_day():
    assert live.ticker_day("KXHIGHNY-26DEC21-B53.5") == "2026-12-21"

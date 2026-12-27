"""Télécharge NBM et HRRR (previous_day1/2) pour les stations Kalshi, dans data/fc/ comme les autres modèles."""
import sys
from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd

import fetch_forecasts as ff
import market_stations  # noqa: F401  (ajoute les stations Kalshi à CITIES)
from config import DATA

EXTRA = ["ncep_nbm_conus", "gfs_hrrr"]
STATIONS = ["KNYC", "KMIA", "KDFW", "KSEA"]


def one(args):
    st, model = args
    path = DATA / "fc" / f"{st}_{model}.csv"
    if path.exists():
        return st, model, "déjà là"
    parts = []
    with httpx.Client() as client:
        for c0 in pd.date_range("2025-03-01", "2026-12-26", freq="QS"):
            end = min(c0 + pd.offsets.QuarterEnd(0), pd.Timestamp("2026-12-26"))
            g = ff.fetch(st, model, str(c0.date()), str(end.date()), client)
            parts.append(g.assign(chunk=str(c0.date())))
    d = pd.concat(parts)
    d.to_csv(path, index=False)
    return st, model, f"{d['lead1'].notna().sum()} jours"


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        for r in pool.map(one, [(s, m) for s in STATIONS for m in EXTRA]):
            print(*r, flush=True)

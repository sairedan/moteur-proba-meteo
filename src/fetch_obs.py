"""Relevés officiels aux stations (METAR via Iowa Environmental Mesonet) -> température max par journée locale.

Le maximum est pris sur toutes les observations de la journée locale (minuit-minuit), arrondi comme l'affichent
les relevés publics : °F entiers aux États-Unis, °C entiers ailleurs.
Limite connue : le max horaire METAR peut manquer un pic entre deux relevés (sous-estimation possible de ~0,5 à 1 °F).
Sortie : data/obs_tmax.csv  colonnes city, date, tmax (unité de la ville), n_obs
"""
import io
import time

import httpx
import pandas as pd

from config import CITIES, DATA, END, START

URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"


def fetch_station(station, year, client):
    a, b = max(pd.Timestamp(START), pd.Timestamp(f"{year}-01-01")), min(pd.Timestamp(END), pd.Timestamp(f"{year}-12-31"))
    params = [("station", station), ("data", "tmpf"), ("tz", "Etc/UTC"), ("format", "onlycomma"),
              ("latlon", "no"), ("missing", "M"), ("trace", "T"),
              ("year1", a.year), ("month1", a.month), ("day1", a.day),
              ("year2", b.year), ("month2", b.month), ("day2", b.day + 0)]
    for attempt in range(4):
        r = client.get(URL, params=params, timeout=300)
        if r.status_code == 200:
            return pd.read_csv(io.StringIO(r.text), na_values=["M"])
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()


def main():
    rows = []
    with httpx.Client() as c:
        for city, (st, lat, lon, tz, unit) in CITIES.items():
            frames = [fetch_station(st, y, c) for y in range(pd.Timestamp(START).year, pd.Timestamp(END).year + 1)]
            df = pd.concat(frames).dropna(subset=["tmpf"])
            t = pd.to_datetime(df["valid"]).dt.tz_localize("UTC").dt.tz_convert(tz)
            v = df["tmpf"].astype(float).values if unit == "F" else (df["tmpf"].astype(float).values - 32) * 5 / 9
            d = pd.DataFrame({"date": t.dt.date.values, "t": v}).groupby("date")["t"].agg(["max", "count"])
            d = d[d["count"] >= 18]  # journée assez couverte
            out = pd.DataFrame({"city": city, "date": d.index, "tmax": d["max"].round().values, "n_obs": d["count"].values})
            rows.append(out)
            print(f"  {city} ({st}) : {len(out)} jours, {out['date'].min()} -> {out['date'].max()}", flush=True)
            time.sleep(2)
    pd.concat(rows).to_csv(DATA / "obs_tmax.csv", index=False)


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    main()

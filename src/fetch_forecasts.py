"""Prévisions telles qu'elles étaient disponibles AVANT le jour visé (API Open-Meteo « previous runs »).

Pour chaque heure h du jour J, temperature_2m_previous_dayN est la valeur prévue par le run disponible N jours
avant h. On en tire, pour chaque modèle, le max prévu sur la journée locale J à l'échéance J-1 (lead 1) et J-2
(lead 2). Lead 1 correspond à une décision prise la veille ; lead 2 est plus prudent.
C'est la correction de la fuite trouvée dans l'ancien backtest (l'API « historical forecast » assemble les runs
du jour même).
Reprend là où il s'est arrêté. Lève QuotaError si le quota Open-Meteo est épuisé.
Sortie : data/fc/<city>_<model>.csv  colonnes date, lead1, lead2
"""
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pandas as pd

from config import CITIES, DATA, END, MODELS

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
FC_START = "2024-01-01"


class QuotaError(Exception):
    pass


def fetch(city, model, start, end, client):
    st, lat, lon, tz, unit = CITIES[city]
    params = {"latitude": lat, "longitude": lon, "models": model, "timezone": tz,
              "hourly": "temperature_2m_previous_day1,temperature_2m_previous_day2",
              "temperature_unit": "fahrenheit" if unit == "F" else "celsius",
              "start_date": start, "end_date": end}
    for attempt in range(6):
        r = client.get(URL, params=params, timeout=120)
        if r.status_code == 429 or "limit exceeded" in r.text.lower():
            if "minutely" in r.text.lower():  # simple limite par minute : on patiente
                time.sleep(65)
                continue
            raise QuotaError(r.text[:200])
        if r.status_code == 200:
            h = pd.DataFrame(r.json()["hourly"])
            h["date"] = pd.to_datetime(h["time"]).dt.date
            g = h.groupby("date").agg(
                lead1=("temperature_2m_previous_day1", lambda s: s.max() if s.notna().sum() >= 20 else None),
                lead2=("temperature_2m_previous_day2", lambda s: s.max() if s.notna().sum() >= 20 else None))
            return g.reset_index()
        if r.status_code == 400:  # modèle non disponible sur cette période
            return pd.DataFrame(columns=["date", "lead1", "lead2"])
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()


def fetch_city(city):
    out_dir = DATA / "fc"
    with httpx.Client() as client:
        for model in MODELS:
            path = out_dir / f"{city}_{model}.csv"
            done = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["date", "lead1", "lead2", "chunk"])
            for c0 in pd.date_range(FC_START, END, freq="QS"):
                tag = str(c0.date())
                if tag in set(done["chunk"].astype(str)):
                    continue
                c1 = min(c0 + pd.offsets.QuarterEnd(0), pd.Timestamp(END))
                df = fetch(city, model, tag, str(c1.date()), client)
                df["chunk"] = tag
                done = pd.concat([done, df], ignore_index=True)
                done.to_csv(path, index=False)
            n = pd.to_numeric(done["lead1"], errors="coerce").notna().sum()
            print(f"  {city} {model}: {n} jours avec prévision", flush=True)


def main():
    (DATA / "fc").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch_city, CITIES))


if __name__ == "__main__":
    main()

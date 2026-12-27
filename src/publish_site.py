"""Un passage de relevés pour le site public (GitHub Actions) : prévisions, prix, historique, page statique.

Historique dans track/ (versionné : chaque ajout est daté par un commit), page dans public/ (non versionnée).
Usage : python publish_site.py
"""
import json
import shutil
import time
from pathlib import Path

import httpx

import live
import meilleure
from config import DATA, RESULTS, ROOT

TRACK, PUBLIC = ROOT / "track", ROOT / "public"
MAX_AGE = 12 * 3600


def main():
    TRACK.mkdir(exist_ok=True)
    PUBLIC.mkdir(exist_ok=True)
    for name in ("JOURNAL", "COMPAR"):  # reprend l'historique commencé sur le PC
        src = getattr(live, name)
        dst = TRACK / src.name
        if src.exists() and not dst.exists():
            shutil.copy(src, dst)
        setattr(live, name, dst)
    with httpx.Client(timeout=httpx.Timeout(60, connect=10)) as client:
        for name, step in (("prévisions", live.step_forecasts), ("relevés", live.step_observed),
                           ("prix", live.step_markets), ("résultats", live.settle_tracks), ("stratégie", meilleure.noter),
                           ("résultats stratégie", meilleure.solder)):
            try:
                step(client)
            except Exception as e:  # une source en panne n'empêche pas de publier le reste
                print(f"{name} : {type(e).__name__} {e}")
                live.STATE["erreurs"][name] = type(e).__name__
    cache = RESULTS / "previsions_live.json"
    if live.STATE["forecasts"]:
        cache.write_text(json.dumps({"t": live.STATE["t_prev"], "forecasts": live.STATE["forecasts"]}, ensure_ascii=False),
                         encoding="utf-8")
    elif cache.exists():  # Open-Meteo refuse : dernières prévisions réussies, si elles ont moins de 12 h
        c = json.loads(cache.read_text(encoding="utf-8"))
        if time.time() - c["t"] < MAX_AGE:
            live.STATE["forecasts"], live.STATE["t_prev"] = c["forecasts"], c["t"]
            print(f"prévisions en cache, vieilles de {(time.time() - c['t']) / 3600:.1f} h")
    if not live.STATE["forecasts"]:
        raise SystemExit("pas de prévisions : page précédente conservée")
    (PUBLIC / "etat.json").write_text(json.dumps(live.snapshot(), ensure_ascii=False), encoding="utf-8")
    shutil.copy(Path(__file__).parent / "live.html", PUBLIC / "index.html")
    for f in TRACK.glob("*.csv"):
        shutil.copy(f, PUBLIC / f.name)
    print("page générée")


if __name__ == "__main__":
    main()

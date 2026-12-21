"""Un passage de relevés pour le site public (GitHub Actions) : prévisions, prix, historique, page statique.

Historique dans track/ (versionné : chaque ajout est daté par un commit), page dans public/ (non versionnée).
Usage : python publish_site.py
"""
import json
import shutil
from pathlib import Path

import httpx

import live
from config import DATA, ROOT

TRACK, PUBLIC = ROOT / "track", ROOT / "public"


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
                           ("prix", live.step_markets), ("résultats", live.settle_tracks)):
            try:
                step(client)
            except Exception as e:  # une source en panne n'empêche pas de publier le reste
                print(f"{name} : {type(e).__name__} {e}")
                live.STATE["erreurs"][name] = type(e).__name__
    if not live.STATE["forecasts"]:
        raise SystemExit("pas de prévisions : page précédente conservée")
    (PUBLIC / "etat.json").write_text(json.dumps(live.snapshot(), ensure_ascii=False), encoding="utf-8")
    shutil.copy(Path(__file__).parent / "live.html", PUBLIC / "index.html")
    for f in TRACK.glob("*.csv"):
        shutil.copy(f, PUBLIC / f.name)
    print("page générée")


if __name__ == "__main__":
    main()

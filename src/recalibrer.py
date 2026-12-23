"""Recalibration quotidienne des stations Kalshi pour le site public (GitHub Actions).

Sans elle, les réglages appris restent figés et vieillissent. Si Open-Meteo ou l'archive des rapports officiels
refuse, les fichiers précédents sont remis en place et le site affiche la date de la dernière recalibration.
Usage : python recalibrer.py
"""
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

import live
import market_stations as ms
from config import DATA, RESULTS

FICHIERS = [DATA / "obs_cli.csv", RESULTS / "market_params.json", RESULTS / "market_scores.csv",
            *[DATA / "fc" / f"{v[1]}_{m}.csv" for v in ms.MARKETS.values() for m in ms.MODELS]]


def main():
    dernier = live.calibration_date()
    if dernier and date.fromisoformat(dernier) >= date.today() - timedelta(days=2):
        print(f"recalibration à jour ({dernier})")
        return
    with tempfile.TemporaryDirectory() as tmp:
        copies = [(f, shutil.copy(f, Path(tmp) / f.name)) for f in FICHIERS]
        try:
            ms.refresh()
        except BaseException:  # y compris un arrêt demandé : jamais de fichiers à moitié écrits
            for f, c in copies:
                shutil.copy(c, f)
            raise
    print(f"recalibré jusqu'au {live.calibration_date()}")


if __name__ == "__main__":
    main()

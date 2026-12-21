"""Lancement de nuit : attend que le quota Open-Meteo revienne, puis prévisions -> évaluation -> tableau de bord.

Réessaie toutes les 30 minutes pendant au plus 18 heures. Écrit son avancement dans results/STATUS.txt.
Usage : python nightly.py
"""
import time
import traceback
from datetime import datetime

import dashboard
import evaluate
import fetch_forecasts
import rolling
from config import RESULTS

RETRY_S, MAX_H = 1800, 18


def status(msg):
    RESULTS.mkdir(exist_ok=True)
    line = f"{datetime.now():%Y-%m-%d %H:%M} {msg}"
    print(line, flush=True)
    with open(RESULTS / "STATUS.txt", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    t0 = time.time()
    while True:
        try:
            status("téléchargement des prévisions (previous runs)…")
            fetch_forecasts.main()
            status("prévisions complètes")
            break
        except fetch_forecasts.QuotaError as e:
            if time.time() - t0 > MAX_H * 3600:
                status(f"abandon : quota toujours épuisé après {MAX_H} h ({e})")
                return
            status(f"quota Open-Meteo épuisé, nouvel essai dans {RETRY_S // 60} min")
            time.sleep(RETRY_S)
        except Exception:
            status("erreur réseau, nouvel essai dans 10 min\n" + traceback.format_exc(limit=2))
            time.sleep(600)
    for lead in ("lead1", "lead2"):
        status(f"recalibration glissante {lead}…")
        rolling.main(lead)
        status(f"évaluation {lead}…")
        evaluate.main(lead)
    status("tableau de bord…")
    try:
        dashboard.main()
    except Exception:
        status("tableau de bord non généré\n" + traceback.format_exc(limit=2))
    status("TERMINÉ")


if __name__ == "__main__":
    main()

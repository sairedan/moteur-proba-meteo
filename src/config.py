"""Villes, stations et unités des marchés « température maximale du jour ».

Stations : celles indiquées dans le code du bot (weather_scanner.py, champ « metar »), plus KLGA pour New York,
la station qu'utilisent à ma connaissance les marchés NYC. Les règles exactes de chaque marché doivent être vérifiées
sur la page du marché ; elles ne sont pas consultables depuis la France.
Tranches : 2 °F pour les villes américaines, 1 °C ailleurs (format habituel de ces marchés).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESULTS = ROOT / "results"

CITIES = {
    #  clé        station IEM  lat       lon        fuseau                 unité
    "NYC":       ("LGA",  40.7769, -73.8740, "America/New_York",    "F"),
    "NYC_JFK":   ("JFK",  40.6413, -73.7781, "America/New_York",    "F"),
    "MIAMI":     ("MIA",  25.7959, -80.2870, "America/New_York",    "F"),
    "DALLAS":    ("DAL",  32.8471, -96.8518, "America/Chicago",     "F"),
    "SEATTLE":   ("SEA",  47.4502, -122.3088, "America/Los_Angeles", "F"),
    "TORONTO":   ("CYYZ", 43.6777, -79.6248, "America/Toronto",     "C"),
    "LONDON":    ("EGLC", 51.5048, 0.0495,   "Europe/London",       "C"),
    "PARIS":     ("LFPB", 48.9694, 2.4414,   "Europe/Paris",        "C"),
    "SEOUL":     ("RKSI", 37.4602, 126.4407, "Asia/Seoul",          "C"),
    "TOKYO":     ("RJTT", 35.5494, 139.7798, "Asia/Tokyo",          "C"),
    "LUCKNOW":   ("VILK", 26.7606, 80.8893,  "Asia/Kolkata",        "C"),
}
BUCKET = {"F": 2.0, "C": 1.0}
START, END = "2023-01-01", "2026-12-19"

# Poids repris du bot (0,40 / 0,25 / 0,25 / 0,10). Le bot utilisait ECMWF AIFS et GraphCast en 3e et 4e modèles,
# mais leur archive est trouée : la composition de l'ensemble aurait changé entre apprentissage et test.
# Remplacés par ICON (DWD) et GEM (Canada), présents sur toute la période. Choix fait avant de voir les scores.
MODELS = {"ecmwf_ifs025": 0.40, "gfs_seamless": 0.25, "icon_seamless": 0.25, "gem_seamless": 0.10}

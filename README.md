# Moteur de probabilités météo : la température max de demain, prévue et vérifiée honnêtement

**Question.** Peut-on prévoir la probabilité que la température maximale d'une ville tombe dans une tranche
de 1 °C ou 2 °F (le format des marchés de prédiction « highest temperature ») mieux que la climatologie, et
ces probabilités sont-elles fiables ? Autrement dit, quand le moteur annonce 30 %, cela arrive-t-il 30 % du temps ?

Ce projet reprend le cœur d'un ancien bot de paris météo, l'audite et le reconstruit proprement.
Il ne contient aucun pari et n'envoie aucun ordre. Les prix de marché sont seulement lus.

## Pourquoi reconstruire : l'audit de l'ancien backtest
L'ancien backtest annonçait un avantage. Il était invalide :
1. **Fuite de prévision.** L'API « historical forecast » renvoie, pour un jour donné, des runs publiés le jour
   même. Le bot décidait à 03h32 UTC avec une prévision qui intégrait des données postérieures.
2. **Prix non exécutables.** Prix horaire moyen pris à ±1 h de la décision, y compris après, sans profondeur de
   carnet. Sorties supposées exécutées au prix cible.
3. **Filtres regardant le futur.** Spread et volume lus après la résolution.
4. **Surapprentissage.** Corrections et multiplicateurs par ville réglés sur 5 à 30 trades, puis validés sur
   ces mêmes données.
5. **Mauvaise vérité terrain.** Réanalyse ERA5 au centre-ville au lieu de la station de résolution, et heure de
   résolution fausse.

## Méthode
- **Vérité terrain :** maximum journalier aux stations officielles (METAR via Iowa Environmental Mesonet),
  journée locale, arrondi au degré entier. 11 stations, de 2023 à 2026 (`src/fetch_obs.py`).
- **Prévisions disponibles avant la décision :** API Open-Meteo « previous runs ». Lead 1 = valeur
  prévue 24 h avant chaque heure, lead 2 = 48 h avant. Quatre modèles : ECMWF IFS, GFS, ICON, GEM
  (`src/fetch_forecasts.py`). L'ancien bot utilisait ECMWF AIFS et GraphCast à la place des deux derniers, mais leur
  archive est trouée. Ils ont été remplacés avant de calculer le moindre score.
- **Quatre prévisions comparées** (`src/engine.py`) :
  - climatologie (relevés passés à ±15 jours de la date) ;
  - logique brute du bot (mêmes poids 0,40 / 0,25 / 0,25 / 0,10, incertitude égale à l'écart entre modèles, plancher 2 °F) ;
  - **EMOS**, la recalibration standard en prévision probabiliste (moyenne et variance corrigées, apprises par ville
    avant juillet 2025, puis figées) ;
  - **EMOS glissant** : la même correction, réapprise chaque semaine sur les derniers jours connus (`src/rolling.py`).
- **Hors échantillon :** apprentissage avant juillet 2025, test de juillet 2025 à décembre 2026.
- **Scores :** Brier multi-tranches, CRPS, erreur absolue, courbe de fiabilité. Intervalles de confiance par
  bootstrap par blocs de semaines (`src/evaluate.py`).
- **Démo :** `results/dashboard.html`, la distribution recalibrée de demain pour chaque ville (`src/dashboard.py`).

## Résultats
Test de juillet 2025 à décembre 2026, 10 villes (LaGuardia pour New York), environ 530 jours par ville. Plus bas = mieux.

| Méthode | Brier J-1 | CRPS J-1 | Brier J-2 | CRPS J-2 |
|---|---|---|---|---|
| Climatologie | 0,918 | 2,65 | 0,917 | 2,65 |
| Bot brut | 0,771 | 1,00 | 0,792 | 1,10 |
| **EMOS figé** | **0,729** | **0,86** | **0,759** | **0,98** |
| EMOS glissant | 0,724 | 0,85 | 0,754 | 0,97 |

CRPS moyen en degrés, °F et °C mélangés selon la ville : il sert à comparer les méthodes, pas à être lu seul.

- **Contre la climatologie :** EMOS gagne dans les 11 stations aux deux échéances (IC 95 % entièrement sous zéro).
- **Contre le bot brut :** à J-1, EMOS figé fait mieux dans 8 stations sur 11, à égalité à Tokyo et Lucknow, et moins
  bien à JFK. L'essentiel du gain vient des biais de station : à Miami, les modèles sont trop froids de 1,9 °F en moyenne.
- **Fiabilité :** quand EMOS figé annonce 35 %, la tranche sort 36 % du temps ; quand il annonce 44 %, 46 %. L'intervalle
  à 80 % contient la vraie valeur dans 89 % des cas : il est un peu trop prudent. La courbe mélange toutes les villes,
  donc des biais opposés peuvent s'y compenser. C'est pourquoi le bot brut y paraît bon malgré un Brier moins bon.
- **EMOS glissant :** ajouté après un premier passage sur la période de test, parce que la correction figée se dégradait
  à JFK (biais de 2,0 °F en apprentissage, 0,3 °F en test). La fenêtre (45 jours à J-1, 90 à J-2) est choisie sur
  l'apprentissage seul, mais l'idée elle-même vient du test : son score est donc à confirmer sur des données nouvelles.
  Il corrige JFK et améliore Séoul, mais il est trop sûr de lui sur les fortes probabilités (63 % annoncés, 53 % observés).
  En moyenne, le gain sur EMOS figé est faible.
- **LaGuardia ou JFK :** les deux stations tombent dans une tranche de 2 °F différente environ 7 jours sur 10. Une
  bonne prévision pour la mauvaise station vise donc souvent la mauvaise tranche.

Graphiques : `results/reliability_lead1.png`, `results/brier_by_city_lead1.png` (et `lead2`). Le tableau de bord utilise
EMOS glissant, pour suivre la dérive des biais.

## Tableau de bord en direct
Double-clic sur `Tableau de bord en direct.bat` (ou `python src/live.py`), page locale http://127.0.0.1:8765.
- Prix publics Kalshi relus toutes les 20 s (New York, Miami, Dallas, Seattle), prévisions toutes les 30 min, trois jours glissants.
- Ces contrats se règlent sur le rapport officiel (CLI) de Central Park, Miami, DFW et SeaTac : le moteur est recalibré
  à part sur ces stations (`src/market_stations.py`, scores dans `results/market_scores.csv`).
- Écart théorique OUI / NON après frais (`src/signals.py`). Le jour même est exclu, car le marché voit les relevés.
- Simulation sans argent : premier écart net d'au moins 8 points par contrat (100 contrats échangés au minimum), règle fixée avant toute mesure,
  soldée avec le résultat officiel (`data/journal_simulation.csv`). Aucun ordre n'est envoyé.

### Historique de performance
La veille à partir de 21h UTC, toutes les probabilités du moteur et du marché sont notées en même temps, une seule fois
par ville et par jour, puis comparées au résultat officiel (score de Brier). Règle fixée le 21/12/2026, avant le premier relevé.

### Version site internet
`src/publish_site.py` fait un relevé et génère une page statique dans `public/`. Le workflow `.github/workflows/site.yml`
le lance environ toutes les 15 minutes (GitHub peut prendre du retard) et à chaque envoi de code, publie la page sur GitHub Pages et enregistre l'historique dans `track/` : chaque
ajout est daté par un commit. Les prix du site ont donc un retard de 15 minutes ou plus.

## Limites
- Une seule période de test (18 mois). Aucun avantage démontré contre un prix de marché : la simulation en direct commence le 21/12/2026.
- Le max horaire METAR peut manquer un pic bref entre deux relevés.
- Les stations retenues sont celles du code du bot, plus KLGA pour New York. Les règles exactes de chaque marché
  sont à vérifier sur leur page.
- La qualité de prévision ne dit rien à elle seule d'un avantage face à un marché. Il faudrait aussi des prix
  exécutables historiques, et ces marchés ne sont pas accessibles depuis la France.

## Lancer
```
.venv\Scripts\python src\fetch_obs.py
.venv\Scripts\python src\nightly.py      # prévisions, recalibration, évaluation, tableau de bord
.venv\Scripts\python -m pytest tests
```

## Sources des données
Prévisions : [Open-Meteo](https://open-meteo.com) (CC BY 4.0). Relevés METAR et rapports CLI :
[Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu). Prix : API publique Kalshi, lecture seule.
Projet de recherche personnel : ni conseil, ni incitation à parier.

# Moteur de probabilités météo : la température max de demain, prévue et vérifiée honnêtement

**Question.** Peut-on prévoir la probabilité que la température maximale d'une ville tombe dans une tranche
de 1 °C ou 2 °F (le format des marchés de prédiction « highest temperature ») mieux que la climatologie, et
ces probabilités sont-elles fiables ? Autrement dit, quand le moteur annonce 30 %, cela arrive-t-il 30 % du temps ?

**Site en ligne :** https://sairedan.github.io/moteur-proba-meteo/

**Face au marché** (anciens prix Kalshi, 489 ville-jours) : **le marché est plus précis que le moteur**. Détail plus bas.

**En bref** (test de juillet 2025 à décembre 2026, veille pour lendemain) : le modèle recalibré fait mieux que la
climatologie (Brier 0,729 contre 0,918) et que l'ancien bot (0,771), et son intervalle à 80 % contient le relevé
80 % du temps. Cela ne prouve aucun avantage contre un marché : cette question est suivie en direct, sans argent,
depuis le 21/12/2026, et les premiers résultats sont défavorables au moteur (trop peu nombreux pour conclure).

Ce projet reprend le cœur d'un ancien bot de paris météo, l'audite et le reconstruit proprement.
Il ne contient aucun pari et n'envoie aucun ordre. Les prix de marché sont seulement lus.

## Stratégie suivie en direct (depuis le 27/12/2026)

Une seule stratégie prend désormais des positions fictives : cinq modèles (dont le NBM) recalés sur les relevés, mélangés
au prix du marché, position si l'écart net atteint 12 points (`src/meilleure.py`). Elle vient du meilleur test sur les anciens
prix (+19,5 %, IC 95 % −5,7 % à +45 % : pas démontré). Règles figées et critère de jugement : `results/strategie_direct.md`.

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
  journée locale, arrondi au degré entier. 11 stations (10 villes, New York en ayant deux), de 2023 à 2026 (`src/fetch_obs.py`).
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

- **Référence simple :** corriger seulement le biais moyen des 45 derniers jours connus (dispersion : écart-type des
  erreurs sur la même fenêtre, `src/reference_biais.py`) donne un Brier de 0,722 à J-1, aussi bon que l'EMOS (0,729 figé, 0,724 glissant). Figée
  avant juillet 2025, la même correction ne donne que 0,747. L'essentiel du gain vient des biais de station, et la
  recalibration complète n'apporte pas grand-chose de plus qu'une correction tenue à jour.
- **Contre la climatologie :** EMOS gagne dans les 11 stations aux deux échéances (IC 95 % entièrement sous zéro).
- **Contre le bot brut :** à J-1, EMOS figé fait mieux dans 8 stations sur 11, à égalité à Tokyo et Lucknow, et moins
  bien à JFK. L'essentiel du gain vient des biais de station : à Miami, les modèles sont trop froids de 1,9 °F en moyenne.
- **Fiabilité :** quand EMOS figé annonce 35 %, la tranche sort 36 % du temps ; quand il annonce 44 %, 46 %. Son intervalle
  à 80 % contient le relevé 80 % du temps (79 % pour le bot brut, 77 % pour EMOS glissant à J-1). La couverture tient
  compte du relevé arrondi au degré. Une première version de ce README annonçait 89 % et « un peu trop prudent » :
  c'était une erreur de calcul (marge de 0,5 degré ajoutée à l'intervalle), corrigée le 23/12/2026. La courbe mélange
  toutes les villes, donc des biais opposés peuvent s'y compenser.
- **EMOS glissant :** ajouté après un premier passage sur la période de test, parce que la correction figée se dégradait
  à JFK (biais de 2,0 °F en apprentissage, 0,3 °F en test). La fenêtre (45 jours à J-1, 90 à J-2) est choisie sur
  l'apprentissage seul, mais l'idée elle-même vient du test : son score est donc à confirmer sur des données nouvelles.
  Il corrige JFK et améliore Séoul, mais il est trop sûr de lui sur les fortes probabilités (63 % annoncés, 53 % observés).
  En moyenne, le gain sur EMOS figé est faible.
- **LaGuardia ou JFK :** les deux stations tombent dans une tranche de 2 °F différente environ 7 jours sur 10. Une
  bonne prévision pour la mauvaise station vise donc souvent la mauvaise tranche.

Graphiques : `results/reliability_lead1.png`, `results/brier_by_city_lead1.png` (et `lead2`). Le tableau de bord utilise
EMOS glissant, pour suivre la dérive des biais.

## Sur les anciens prix Kalshi
`src/backtest_marche.py` rejoue la règle sur les contrats réglés des quatre stations : la veille à 23h UTC, moteur en
ligne (45 jours, incertitude élargie) contre cours de clôture de l'heure. 489 ville-jours, en journées tirées au sort
entre juillet 2025 et décembre 2026 (le débit public de Kalshi n'a pas permis de tout télécharger ; données dans
`data/kalshi_historique.csv`).

| | Brier (bas = mieux) | Positions | Rendement sur les sommes engagées (IC 95 %) |
|---|---|---|---|
| Marché seul | 0,638 | – | – |
| Moteur seul | 0,680 | 802 | +6,6 % (de −0,9 % à +14,4 %) |
| Mélange 50 / 50 | 0,639 | 274 | +2,1 % (de −13 % à +18 %) |

- L'écart de Brier moteur - marché est de +0,042 (IC 95 % : +0,018 à +0,065) : **le moteur est moins précis que le marché**.
- Ce n'est **pas** la règle du direct : ici une seule décision la veille à 23h UTC, alors que la simulation en direct
  prend le premier écart vu, à chaque passage, jusqu'à deux jours avant.
- Le rendement de +6,6 % est fragile : non distinguable de zéro ; +4,0 % avec 1 centime de coût d'exécution de plus par
  contrat, -0,8 % avec 3 centimes. La quantité disponible au cours affiché n'est pas connue.
- Heure de publication des prévisions : la série « à 24 h » d'Open-Meteo est datée du calcul du modèle, pas de sa mise
  en ligne quelques heures plus tard. Avec la série « à 48 h », sûrement disponible à l'heure de la décision, le Brier
  du moteur passe à 0,709 (marché 0,636) et le rendement à 0,0 %. Le même point vaut pour les scores à J-1 plus haut :
  ils sont sans doute un peu favorables au moteur.
- Le mélange ne bat pas le marché : sur ces données, le moteur n'apporte pas d'information démontrée en plus des prix.
- Intervalles par bootstrap par blocs d'une semaine. Le moteur et son facteur 1,13 ont été choisis sur des données
  antérieures, mais le facteur a été ajouté après avoir vu le défaut sur cette période.

## Tableau de bord en direct
Double-clic sur `Tableau de bord en direct.bat` (ou `python src/live.py`), page locale http://127.0.0.1:8765.
- Prix publics Kalshi relus toutes les 20 s (New York, Miami, Dallas, Seattle), prévisions toutes les 30 min, trois jours glissants.
- Ces contrats se règlent sur le rapport officiel (CLI) de Central Park, Miami, DFW et SeaTac : le moteur est recalibré
  à part sur ces stations, sur les 45 derniers jours connus aux deux échéances (`src/market_stations.py`, scores dans
  `results/market_scores.csv`).
- Sur 45 jours, l'incertitude apprise était trop étroite : 76 % de couverture pour 80 % annoncés. Depuis le 23/12/2026,
  elle est multipliée par 1,13, facteur choisi sur mars 2024 - juin 2025. En test : 80 %, Brier inchangé (0,708).
  Ce défaut a été repéré sur la période de test : la correction reste à confirmer sur des données nouvelles.
- Sur le site, la recalibration est relancée chaque jour (`src/recalibrer.py`). Si une source refuse, les réglages
  précédents sont gardés et la page affiche leur date.
- Écart théorique OUI / NON après frais (`src/signals.py`). Le jour même est exclu, car le marché voit les relevés.
- Simulation sans argent : premier écart net d'au moins 8 points par contrat (100 contrats échangés au minimum), 100 contrats fictifs par position, règle fixée avant toute mesure,
  soldée avec le résultat officiel (`track/journal_simulation.csv` pour le site, `data/` sur le PC). Aucun ordre n'est envoyé.

### Historique de performance
La veille à partir de 21h UTC, toutes les probabilités du moteur et du marché sont notées en même temps, une seule fois
par ville et par jour, puis comparées au résultat officiel (score de Brier). Règle fixée le 21/12/2026, avant le premier relevé.

Critère d'arrêt, fixé le 23/12/2026 (après les premiers résultats) : si, après au moins 100 ville-jours soldés, l'erreur
du moteur dépasse celle du marché au-delà de la marge à 95 %, le moteur est déclaré moins bon que le marché et ses
écarts ne sont plus présentés comme une piste. Le critère est calculé dans `src/live.py` (`bilan`) et son avancement
est affiché sur la page.

### Version site internet
`src/publish_site.py` fait un relevé et génère une page statique dans `public/`. Le workflow `.github/workflows/site.yml`
le lance environ toutes les 15 minutes (GitHub peut prendre du retard) et à chaque envoi de code, publie la page sur GitHub Pages et enregistre l'historique dans `track/` : chaque
ajout est daté par un commit. Les prix du site ont donc un retard de 15 minutes ou plus.

## Limites
- Une seule période de test (18 mois). Aucun avantage démontré contre un prix de marché ; la simulation en direct a commencé le 21/12/2026.
- Le max horaire METAR peut manquer un pic bref entre deux relevés.
- Les stations retenues sont celles du code du bot, plus KLGA pour New York. Les règles exactes de chaque marché
  sont à vérifier sur leur page.
- Simulation : la quantité disponible au prix affiché n'est pas vérifiée ; les positions d'une même ville et d'un même
  jour ne sont pas indépendantes ; certains signaux sont pris plus tôt que l'échéance testée ; le moteur n'utilise pas
  le prix du marché. Les règles de la simulation n'ont pas été changées après les premières pertes, et l'historique
  complet reste visible dans `track/`. Seule la version du moteur a changé le 23/12/2026 (incertitude élargie).
- La qualité de prévision ne dit rien à elle seule d'un avantage face à un marché. Il faudrait aussi des prix
  exécutables historiques, et ces marchés ne sont pas accessibles depuis la France.

## Lancer
Python 3.12 ou plus. Les données déjà téléchargées (`data/`) sont dans le dépôt : tests, évaluation et test sur anciens
prix se relancent sans rien retélécharger, sauf la liste des contrats Kalshi.

Windows :
```
git clone https://github.com/sairedan/moteur-proba-meteo
cd moteur-proba-meteo
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
Linux ou macOS : remplacer l'activation par `source .venv/bin/activate`.

```
python -m pytest tests
python src/evaluate.py lead1          # scores du tableau, J-1 (lead2 pour J-2)
python src/reference_biais.py         # correction simple du biais (0,722)
python src/backtest_marche.py         # anciens prix Kalshi
python src/live.py                    # tableau de bord local
```
Pour repartir de zéro (long, quotas gratuits) : `python src/fetch_obs.py`, puis `python src/nightly.py`
(prévisions, recalibration, évaluation) et `python src/market_stations.py` (stations Kalshi).

## Sources des données
Prévisions : [Open-Meteo](https://open-meteo.com) (CC BY 4.0). Relevés METAR et rapports CLI :
[Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu). Prix : API publique Kalshi, lecture seule.
Projet de recherche personnel : ni conseil, ni incitation à parier.

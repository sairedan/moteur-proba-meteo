# Recherche d'un avantage contre Kalshi : protocole fixé avant les résultats

Écrit le 27/12/2026, avant tout calcul avec les nouvelles prévisions.

## Données
- Contrats Kalshi réglés de `data/kalshi_historique.csv` (KNYC, KMIA, KDFW, KSEA) : cours acheteur et vendeur la veille
  à 23h UTC, résultat publié par Kalshi.
- Prévisions « previous_day1 » d'Open-Meteo : les 4 modèles du moteur, plus NBM (`ncep_nbm_conus`, blend officiel
  du service météo américain) et HRRR (`gfs_hrrr`, modèle à haute résolution).
- Vérité pour l'apprentissage : relevé CLI de `data/obs_cli.csv`. Seuls les relevés antérieurs de deux jours au
  moins au jour prévu servent à apprendre.

## Découpage
- Mise au point : ville-jours Kalshi avant le 1er avril 2026. Tous les choix se font ici.
- Test : ville-jours à partir du 1er avril 2026. Il est lancé une seule fois, avec le candidat choisi, sans
  retouche ensuite.

## Candidats
- C0 : moteur actuel (EMOS glissant 45 jours sur la moyenne des 4 modèles, incertitude x1,13).
- C1 : EMOS glissant sur NBM seul.
- C2 : régression glissante sur les 6 modèles (moyenne), incertitude tirée des erreurs récentes.
- C3 : mélange du meilleur modèle et du marché (pool logarithmique, poids appris en mise au point).

## Critères
- Précision : Brier par ville-jour (6 tranches), écart avec le marché et intervalle à 95 % (bootstrap par semaine).
- Règle de position : écart net de frais Kalshi (0,07·p·(1−p)) d'au moins 8 points, volume d'au moins 100,
  achat au cours vendeur affiché. Rendement sur les sommes engagées, intervalle à 95 %.
- Choix du candidat en mise au point : meilleur Brier. Seuil de la règle choisi en mise au point parmi 5, 8, 12 points.
- Verdict « avantage » seulement si, sur le test, le rendement de la règle a un intervalle à 95 % entièrement
  au-dessus de zéro. Sinon : pas d'avantage démontré.

## Limites connues d'avance
- Prix à 23h UTC seulement : rien sur l'ouverture des marchés ni sur la journée même.
- Achat supposé possible au cours vendeur affiché, pour la taille voulue.
- Kalshi règle désormais sur The Weather Company ; l'historique suppose une vérité CLI pour l'apprentissage.

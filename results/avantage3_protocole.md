# Troisième essai : le jour même, avec les températures déjà relevées. Protocole fixé avant les prix

Écrit le 27/12/2026. Les essais 1 et 2 n'ont pas trouvé d'avantage.

- Décision : le jour même à 14h, heure locale de la station.
- Prix : cours acheteur et vendeur Kalshi à cette heure, mêmes contrats que `data/kalshi_historique.csv`.
- Relevés : températures METAR de la station (archive IEM) du jour, jusqu'à 13h locales au plus tard (marge d'une heure
  sur l'heure de décision) ; on en tire le maximum atteint.
- Prévision : bulletin NBM de 12h UTC la veille (`data/nbm_12h.csv`).
- Modèle : hausse restante (relevé CLI final moins maximum atteint) expliquée par une régression linéaire sur
  l'écart (NBM moins maximum atteint), une par station ; loi normale pour l'erreur, coupée sous le maximum atteint.
  Coefficients appris sur tous les jours avant le 1er avril 2026, puis figés.
- Candidats : modèle seul ; modèle mélangé au marché (poids appris en mise au point).
- Mise au point avant le 1er avril 2026, test ensuite, lancé une fois. Seuil d'écart choisi parmi 5, 8, 12 points.
- Verdict « avantage » seulement si, sur le test, le rendement net de frais a un intervalle à 95 % au-dessus de zéro,
  et reste positif avec 1 centime de coût en plus par contrat.
- Limite connue : ces jours ont déjà servi aux tests précédents ; un résultat positif devra être confirmé en
  simulation sur de nouveaux jours.

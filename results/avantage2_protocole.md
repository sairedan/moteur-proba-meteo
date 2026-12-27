# Second essai : parier à l'ouverture des marchés. Protocole fixé avant le téléchargement des prix

Écrit le 27/12/2026. Le premier essai (`avantage_resultats.md`) décidait la veille à 23h UTC et n'a pas trouvé d'avantage.

- Décision : la veille à 17h UTC, deux heures après l'ouverture des marchés (15h UTC).
- Prix : cours acheteur et vendeur Kalshi à cette heure, mêmes contrats que `data/kalshi_historique.csv`.
- Prévision : bulletin officiel NBM station (NBS, archive IEM), calcul de 12h UTC la veille, publié avant la décision ;
  maximum et écart type du bulletin, avec un biais par station et un facteur d'incertitude appris sur la mise au point.
- Candidats : NBM seul ; NBM mélangé au marché (poids appris sur la mise au point).
- Mise au point avant le 1er avril 2026, test ensuite, lancé une fois. Seuil d'écart choisi parmi 5, 8, 12 points.
- Verdict « avantage » seulement si, sur le test, le rendement net de frais a un intervalle à 95 % au-dessus de zéro,
  et reste positif avec 1 centime de coût en plus par contrat.
- Limite connue : ces jours ont déjà servi au test du premier essai ; un résultat positif devra être confirmé en
  simulation sur de nouveaux jours avant d'être présenté.

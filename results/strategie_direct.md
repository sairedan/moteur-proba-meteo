# Stratégie suivie en direct : règles fixées le 27/12/2026, avant la première position

- Décision : la veille, au premier relevé entre 20h et 4h UTC, une seule fois par ville et par jour.
- Modèles : ECMWF, GFS (compté double), ICON, GEM, NBM ; moyenne recalée par régression sur les 45 derniers jours
  connus, incertitude = erreur récente x 0,9. Mélange avec le prix : 60 % modèles, 40 % marché (pool logarithmique).
- Position fictive de 100 contrats au cours affiché si l'écart net de frais atteint 12 points et le volume 100.
- Au test sur les anciens prix (`avantage_resultats.md`) : rendement +19,5 %, IC 95 % [−5,7 % ; +45 %] : pas démontré.
- Réglages figés. Jugement après au moins 100 positions soldées : un avantage n'est retenu que si l'intervalle à 95 %
  du rendement est entièrement au-dessus de zéro.
- En direct, les prévisions sont celles réellement disponibles à l'heure de la décision ; le test sur le passé en
  utilisait en partie de plus tardives, le direct peut donc faire moins bien.
- L'ancienne règle (écart de 8 points, moteur seul) ne prend plus de position à partir du 28/12/2026 ; son
  historique reste publié.

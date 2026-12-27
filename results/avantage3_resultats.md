# Troisième essai : le jour même à 14h locales — résultats du 27/12/2026

Protocole fixé avant les prix (commit 70c2d15), choix figés avant le test (commit 7e76d58).

- Test (avril – décembre 2026, 299 ville-jours, lancé une fois) : modèle seul (relevés jusqu'à 13h + NBM),
  Brier 0,601 contre 0,351 pour le marché. 719 positions, 16 % gagnées, rendement −14 %, IC 95 % [−31 % ; +4 %].
- Le mélange retenu en mise au point donne un poids nul au modèle : il n'ajoute rien au prix, aucune position.
- Verdict : **pas d'avantage démontré.** Le jour même, le marché sait beaucoup plus que ce modèle.
- Limite : le modèle est simple (maximum relevé avant 13h et NBM de la veille), sans les relevés de la dernière heure
  ni ceux à 5 minutes.

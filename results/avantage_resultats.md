# Recherche d'un avantage contre Kalshi : résultats (27/12/2026)

Protocole fixé avant les résultats : `avantage_protocole.md` (commit 6e24ff9). Choix figés avant le test : commit c9dc233.

## Mise au point (juillet 2025 – mars 2026, 199 ville-jours)
| Candidat | Brier modèle | Brier marché |
|---|---|---|
| C0 moteur actuel | 0,666 | 0,646 |
| C1 NBM seul | 0,645 | 0,646 |
| C2 6 modèles (dont NBM et HRRR) | 0,633 | 0,646 |
| C3 C2 mélangé au marché (poids 0,6) | 0,618 | 0,646 |

Retenu : C3, seuil d'écart 12 points.

## Test (avril – décembre 2026, 290 ville-jours, lancé une fois)
- Brier C3 0,643 contre 0,633 pour le marché ; écart +0,010, IC 95 % [−0,010 ; +0,031] : pas meilleur que le marché.
- Règle de position : 110 positions, 46 % gagnées, rendement +19,5 %, IC 95 % [−5,7 % ; +45 %] : pas démontré.
- Verdict du protocole : **pas d'avantage démontré.**

## Vérifications après coup (ne servent pas à choisir)
- Moteur actuel C0 sur le test : Brier 0,689, nettement moins bon que le marché.
- C3 sans HRRR : rendement +6,6 %, IC [−18 % ; +32 %].
- C3 avec des prévisions plus vieilles d'un jour (sûrement disponibles à 23h UTC) : Brier 0,658 contre 0,630, nettement moins bon que le marché.
  Une partie du bon résultat à 24 h peut donc venir de prévisions pas encore publiées à l'heure de la décision.

## Ce que ça veut dire
Les ajouts (blend officiel NBM, HRRR, mélange avec le prix) rapprochent beaucoup le moteur du marché, mais ne le dépassent pas
de façon démontrable à 23h UTC la veille. Le marché intègre déjà ces sources.

## Correction (27/12)
Le « HRRR » de ce test n'apporte pas de modèle supplémentaire : à 24 h, Open-Meteo renvoie les mêmes valeurs que
`gfs_seamless`, déjà utilisé par le moteur (2184 heures sur 2184 identiques à New York, août à octobre 2026).
Le candidat C2 compte donc 5 modèles distincts, GFS/HRRR pesant double. Seul le NBM est une source nouvelle.
Le fait que le résultat change quand on retire ce doublon confirme qu'il est fragile.

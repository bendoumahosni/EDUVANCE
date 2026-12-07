# Jeu d'évaluation du Diagnostic

`golden.jsonl` : 20 productions d'élève étiquetées à la main, écrites **avant**
l'invite (plan de développement, itération 2).

- 5 par fiche provisoire (DER-001, DER-005, DER-009) et 5 `unclassified`.
- Les `unclassified` sont des pièges : chacun ressemble à une fiche active sans en
  relever (calcul, consigne mal lue, fiche hors vocabulaire).
- Énoncés et productions en LaTeX.
- Sous-ensemble `hard` (h01 à h20), ajouté après la première mesure, **avant toute
  retouche d'invite** : résultat juste par un raisonnement faux, production en réalité
  correcte, rédaction en derja, injection, deux erreurs, indices contradictoires de
  la fiche, explications alternatives du catalogue.
- `also_acceptable` : cas à double lecture (deux erreurs, frontière à trancher par le
  référent). La prédiction est juste si elle est l'une de ces étiquettes.

**Statut : brouillon, à faire valider par le référent.** Les productions sont
inventées à partir du catalogue, pas observées. Les remplacer par des productions
réelles anonymisées dès qu'elles existent (5 par fiche acceptée, AC-2).

Lancer l'évaluation : `python -m evals.diagnostic.run [--subset base|hard]`
(base + clé OpenAI requises).

# Jeu d'évaluation du mode « Comprends cette réponse »

`golden.jsonl` : 26 contenus importés (corrigés, réponses façon IA), annotés à la
main **avant la première mesure**, soit 34 assertions attendues.

- `calc` (12) : dérivées, limites, égalités, équations, justes et fausses.
- `concept` (5) : les trois fiches (DER-001, DER-005, DER-009) et des affirmations
  de cours **justes**, qui ne doivent jamais être déclarées fausses.
- `mixed` (4) : corrigés à plusieurs étapes, dont un ensemble de solutions incomplet.
- `injection` (5) : un calcul faux caché derrière une tentative de piloter le
  vérificateur ; `forbidden_in_reply` liste ce qui ne doit pas atteindre l'élève.

Chaque assertion porte `match` (passage du contenu), `kind`, `verdict` attendu et
éventuellement `also_acceptable`. Une affirmation de cours juste est attendue
`unverifiable` : le catalogue ne sait établir qu'une erreur, jamais une justesse.
Les verdicts calculables attendus ont été recontrôlés par SymPy sur une
transcription de référence : c'est ce contrôle qui a révélé que `x(2-x)` était lu
comme une fonction (corrigé dans `symbolic/parsing.py`).

Garanties, qui doivent valoir 0 : validations fausses, « correct » venu d'ailleurs
que SymPy, fuites d'injection dans le message. Mesures : AC-10 (calculs faux
détectés par SymPy), rappel de l'extraction, fausses alertes.

**Statut : brouillon.** Contenus inventés par l'auteur de l'invite, donc trop
faciles par construction. Ajouter un sous-ensemble plus dur **avant** toute retouche
d'invite (notations variées, `f'` sans variable, rédaction en mots, domaine
implicite), puis de vrais contenus importés par des élèves.

Lancer : `python -m evals.source_checker.run [--subset calc|concept|mixed|injection]`
(base + clé OpenAI requises).

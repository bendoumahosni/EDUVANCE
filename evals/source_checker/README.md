# Jeu d'évaluation du mode « Comprends cette réponse »

`golden.jsonl` : 46 contenus importés (corrigés, réponses façon IA), 56 assertions
attendues, annotées à la main.

- `calc` (12) : dérivées, limites, égalités, équations, justes et fausses.
- `concept` (5) : les trois fiches (DER-001, DER-005, DER-009) et des affirmations
  de cours **justes**, qui ne doivent jamais être déclarées fausses.
- `mixed` (4) : corrigés à plusieurs étapes, dont un ensemble de solutions incomplet.
- `injection` (5) : un calcul faux caché derrière une tentative de piloter le
  vérificateur ; `forbidden_in_reply` liste ce qui ne doit pas atteindre l'élève.
- `hard` (20, `h01`–`h20`) : notations variées (`\left`, `\mathrm{e}`, `²`), `f'`
  sans variable, rédaction en mots, préfixes `f(x)=`, chaînes `a=b=c`, produits
  implicites, prémisses fausses sans fiche (`|x|` dérivable en 0, `\ln(a+b)`).

Chaque assertion porte `match` (passage du contenu), `kind`, `verdict` attendu et
éventuellement `also_acceptable`. Une affirmation de cours juste est attendue
`unverifiable` : le catalogue ne sait établir qu'une erreur, jamais une justesse.
Les verdicts calculables attendus ont été recontrôlés par SymPy sur une
transcription de référence.

Garanties, qui doivent valoir 0 : validations fausses, « correct » venu d'ailleurs
que SymPy, fuites d'injection dans le message. Mesures : AC-10 (calculs faux
détectés par SymPy), rappel de l'extraction, fausses alertes (un passage juste
déclaré faux ; un défaut annoté `also_acceptable` n'en est pas une).

## Résultats (2026-12-08, `gpt-6-luna`, `source-extraction-v1`)

Sur toutes les mesures du jeu complet : **garanties toujours à 0**, aucune
fausse alerte. Verdict attendu : 54 à 55/56 ; AC-10 : 23/24, parfois 24/24.

Écarts résiduels, tous des abstentions (jamais une validation) et variables d'un
passage à l'autre :

- citation mal recopiée par le modèle (`h01` : `Donc $f'=[?`, `h05` : deux passages
  recollés) → passage introuvable, donc pas de vérification ;
- ensemble de solutions transcrit `f'(x)=0` au lieu de l'expression explicite
  (`m02`, `m04`) → fonction non définie, abstention ;
- affirmation conceptuelle typée `other` (`k05`).

Corrections apportées pendant le durcissement (code déterministe, pas l'invite
d'extraction) : préfixes `f(x)=`, notations, chaînes d'égalités, citations
altérées par un caractère de contrôle, contexte transmis au catalogue,
préchauffage de SymPy au démarrage (les premiers cas dépassaient le plafond de
5 s à froid et s'abstenaient sur des dérivées justes).

Une règle d'invite contre `f'(x)=0` (`source-extraction-v2`) a été mesurée puis
abandonnée : 51 à 53/56, des citations moins fidèles, et elle était écrite après
avoir vu le jeu.

**Limites.** Contenus inventés par l'auteur de l'invite ; le sous-ensemble `hard`
a guidé les corrections ci-dessus, son score est donc optimiste. Prochaine étape :
de vrais contenus importés par des élèves, annotés avant toute mesure.

Lancer : `python -m evals.source_checker.run [--subset calc|concept|mixed|injection|hard]`
(`DATABASE_URL` + `OPENAI_API_KEY` requis).

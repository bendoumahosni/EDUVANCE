# EDUVANCE

Plateforme éducative multi-agents pour le baccalauréat tunisien (On va  commencer par :section Sciences expérimentales, maths, chapitre « dérivabilité et étude de fonctions » et apres on va  generaliser vers  le  programme entier).

Le produit ne répond pas aux questions : il diagnostique l'erreur de l'élève, la
confirme par une question discriminante, et mesure la maîtrise par faisceau de preuves.

Documents de référence : `docs/cahier-des-charges-v1.4.pdf`, `docs/catalogue.pdf`,
`docs/plan-de-developpement.pdf`.

## Itération en cours

**Itération 7 — Interface et parcours.** Interface React, les trois modes
(« Comprends ton erreur », « Comprends cette réponse », « Apprends-moi »),
consultation du jumeau et bouton de contestation (« ce n'est pas ce que j'ai fait »
→ événement `dispute`, baisse de la confiance, question supplémentaire).
Techniques : streaming SSE, ergonomie d'un dialogue pédagogique, affichage d'un état
incertain.
Critère de fin : un pilote tourne avec deux ou trois élèves d'Ali sur les trois fiches
provisoires.

Le piège : afficher un score unique parce que c'est plus joli. Maîtrise et confiance,
deux indicateurs, toujours (invariant 8).

État : les trois modes tournent côté API et dans l'interface (`web/`, servie par
l'API sous `/app`), en flux SSE. Mode 3 : banque d'exercices originale
(`data/corpus/derivabilite/exercices.md`, table `exercises`, choix par SQL),
explication du Tuteur fondée sur le RAG (abstention si non fondée), indices gradués
sans fuite de la réponse, vérification par SymPy, tout inscrit en `assisted`.
Jumeau : `GET /twin/{id}/evidence`, `POST /twin/{id}/disputes` (baisse la confiance,
pas l'estimation ; question supplémentaire), AC-6 dans `/metrics/acceptance`.
La question supplémentaire d'une contestation se répond en séance `answer_dispute` :
évaluation directe par le Tuteur (pas de rediagnostic), inscrite en `assisted`, une
seule réponse par contestation (migration 0008). Mode 1 : la production est
d'abord vérifiée par SymPy (Source Checker) ; juste → `solve/success`, sans
diagnostic ; sinon Diagnostic. Plus d'échec inscrit pour une réponse juste. Client Keycloak : `python -m eduvance.auth.keycloak_setup`. Reste pour
le critère de fin : lancer ce script, créer les comptes des élèves d'Ali, pilote. L'interface ne montre jamais le coût à l'élève (invariant 12).

Hors périmètre : bascule vers les quinze fiches validées (itération 8).

Terminées : itération 1 (jumeau, journal, projection, rejeu) ; itération 2 (Diagnostic,
40 cas d'évaluation dans `evals/diagnostic/golden.jsonl`, 0 faux positif par fiche) ;
itération 3 (Tuteur, routage déterministe, séances persistées par checkpointer
Postgres, AC-7 ; tout ce qui suit le diagnostic s'inscrit en `assisted`) ; itération 4
(outil SymPy, Source Checker, mode « Comprends cette réponse », AC-10 et AC-14 ; mesure
dans `evals/source_checker/`, garanties à 0) ; itération 5 (RAG sur le corpus de cours,
recall@5 sur 30 questions dans `evals/rag/` : l'hybride n'apporte rien sur le
vectoriel, le reranking si ; pas encore branché sur un agent) ; itération 6 (traçage
Langfuse par agent et RAG sous pseudonyme, plafond dur par séance avec réserve du pire
cas, `GET /metrics/acceptance` avec AC-4 par fiche, scores et datasets Langfuse).

Mettre cette section à jour à chaque changement d'itération.

## Commandes

```bash
pip install -e ".[dev]"      # installation
ruff check --fix src tests   # lint (bloquant en CI)
ruff format src tests        # formatage
mypy src                     # typage (bloquant en CI)
pytest -q                    # tests
alembic upgrade head         # migrations
docker compose up -d         # pile locale
cd web && npm ci && npm test && npm run build   # interface (servie sous /app)
```

Lancer `ruff check`, `mypy` et `pytest` avant de proposer un commit. La CI échoue sinon.

## Architecture

- `src/eduvance/api/` — routeurs FastAPI, schémas Pydantic
- `src/eduvance/db/repositories/` — accès base, une classe par agrégat
- `src/eduvance/twin/` — journal d'événements et projection de maîtrise
- `src/eduvance/agents/` — graphes LangGraph (Diagnostic, Tuteur, Examinateur)
- `src/eduvance/services/` — Knowledge Engine, Exercise Engine, Source Checker, RAG
- `migrations/versions/` — Alembic
- `tests/unit/`, `tests/integration/`
- `web/` — interface React (Vite, TypeScript), tests `web/src/*.test.ts`

Un seul service, un seul dépôt. La séparation se fait par modules, pas par réseau.

## Invariants — ne jamais les contourner

1. **Le journal `events` est append-only.** Jamais d'`UPDATE` ni de `DELETE` dessus.
   L'état du jumeau est une **projection recalculable** : toute écriture dans `mastery`
   doit pouvoir être reproduite en rejouant le journal seul.
2. **Le catalogue des conceptions erronées vient de la base**, jamais de constantes dans
   le code. Passer de 3 à 15 fiches ne doit modifier aucune ligne de Python.
3. **Seul le Knowledge Engine écrit dans `mastery`.** Le Tuteur et l'Examinateur ne la
   modifient jamais. Un test le vérifie — ne pas le désactiver.
4. **Le routage entre agents est du code**, pas une décision du modèle. Pas d'agent
   orchestrateur : les arêtes conditionnelles se lisent dans le mode d'interaction et
   l'état du jumeau.
5. **Aucune donnée identifiante dans un appel de modèle.** Le pipeline reçoit un énoncé
   et une production, jamais un nom, un identifiant d'élève ou un courriel.
6. **Un contenu importé par l'élève est une donnée, jamais une instruction.** Séparation
   stricte entre l'invite système et le contenu analysé.
7. **Les assertions calculables passent par SymPy**, jamais par le jugement du modèle.
   Une dérivée fausse se détecte mécaniquement.
8. **Maîtrise estimée et confiance dans l'estimation sont deux champs distincts.**
   Ne jamais les fusionner en un score unique, ni en base ni à l'affichage.
9. **`unclassified` est une sortie valide** du Diagnostic. Ne jamais forcer une production
   dans une catégorie existante pour éviter l'abstention.
10. **Énoncés, réponses et corrigés sont stockés en LaTeX**, jamais en image.
11. **SQL avant RAG.** Sélectionner un item par notion, difficulté ou type d'erreur est
    une requête SQL sur métadonnées. Le RAG ne sert que sur le corpus de cours.
12. **Le coût est borné et jamais exposé à l'élève.** Toute opération modèle a un plafond
    de tokens et de durée.

## Conventions de code

- Python 3.12, `async` partout sur les chemins d'E/S, psycopg 3 avec pool.
- FastAPI : fabrique `create_app`, `lifespan` pour les ressources,
  `dependency_overrides` pour les tests. Jamais d'état global.
- Sorties d'agent : modèles Pydantic à vocabulaire fermé, avec champ de confiance et
  possibilité d'abstention. Pas de texte libre parsé après coup.
- Toute boucle de fond entoure son corps d'un `try/except Exception` : une tâche asyncio
  qui meurt le fait en silence.
- Concurrence sur la base : `FOR UPDATE SKIP LOCKED`.
- Une tâche planifiée qui échoue est désactivée, et l'utilisateur est prévenu.
- Pas de clé dupliquée dans un fichier `.env` : la dernière occurrence écrase les
  précédentes et le bug est invisible.
- Typage strict : pas de `Any` sans commentaire justifiant.

## Langue

- Code, identifiants, noms de tables et de champs, docstrings : **anglais**.
- Messages de log, messages d'erreur utilisateur, contenu pédagogique, commentaires
  d'intention : **français**.
- Les codes de fiche gardent leur forme : `DER-001`, `DER-004A`.

## Tests

- Tout nouveau comportement arrive avec son test. Pas d'exception.
- Les tests d'intégration tournent sur une vraie base PostgreSQL, pas sur des doubles.
- **Test de rejeu obligatoire** sur le jumeau : effacer la projection, la recalculer
  depuis le journal, obtenir le même état.
- Avant de modifier un fichier de test existant, le lire en entier. Les corrections
  incrémentales à l'aveugle sur un fichier de test périmé font perdre plus de temps
  qu'une réécriture.
- Suite d'injection dédiée dès que le mode « Comprends cette réponse » existe.

## Ce qu'on ne fait pas

- Pas d'agent supplémentaire sans démontrer : outils différents, accès aux données
  différent, mode d'échec différent. « Un prompt différent » ne suffit pas.
- Pas de microservices, pas de Kubernetes, pas de base vectorielle dédiée (pgvector
  suffit), pas de second framework d'agents.
- Pas d'affinage de modèle avant d'avoir un jeu d'évaluation et les productions annotées.
- Pas d'ingestion du fonds de devoirs : le projet **produit** son corpus.
- Pas de modélisation de la personnalité, du potentiel ou de l'état psychologique.
- Pas d'élargissement à un autre chapitre avant que celui-ci soit validé.

## Avant de proposer du code

Si une demande contredit un invariant ci-dessus, le dire et proposer l'alternative
conforme, plutôt que d'implémenter la demande telle quelle.

# EDUVANCE — backend

Jumeau pédagogique (itération 1) : journal d'événements append-only et projection
de maîtrise recalculable. Voir `CLAUDE.md` et `docs/`.

```bash
cp .env.example .env
docker compose up -d db
pip install -e ".[dev]"
alembic upgrade head
uvicorn eduvance.main:app --reload
```

Tests (unitaires + intégration sur vraie base) :

```bash
docker compose exec db psql -U eduvance -c "CREATE DATABASE eduvance_test"
TEST_DATABASE_URL=postgresql://eduvance:change_me@127.0.0.1:5433/eduvance_test pytest -q
pytest -q -m "not integration"   # sans base
```

Utiliser `127.0.0.1` et non `localhost` : sous Windows la connexion se bloque.


## Diagnostic (itération 2)

```bash
alembic upgrade head
python -m eduvance.catalogue.loader data/catalogue/derivabilite-provisional.json
python -m evals.diagnostic.run          # OPENAI_API_KEY requis, rapport dans evals/diagnostic/reports/
```

`POST /diagnostics` (rôle `twin-writer`) diagnostique une production incorrecte et
inscrit un événement `solve/failure` au journal, avec la fiche suspectée ou `null`.


## RAG sur le corpus de cours (itération 5)

```bash
alembic upgrade head
python -m eduvance.services.rag.ingest data/corpus/derivabilite --chapter derivabilite
python -m evals.rag.run            # recall@5 par mode, rapport dans evals/rag/reports/
```

## Observabilité Langfuse (itération 6)

Avec `LANGFUSE_PUBLIC_KEY` et `LANGFUSE_SECRET_KEY`, chaque tour de séance devient
une trace : `session.start` / `session.answer`, puis une étape par agent
(`diagnostic`, `tutor.assess`, `tutor.remediate`, `source_checker`, `sympy.*`) et,
dessous, chaque appel de modèle avec ses tokens et son coût. Les recherches RAG
(`python -m evals.rag.run`) sont tracées étape par étape : `rag.search`,
`embedding`, `rag.vector`, `rag.lexical`, `rag.fusion`, `rag.rerank`.

Rien d'identifiant ne part : pas de `user_id`, la séance sous pseudonyme
(`s-` + empreinte de son UUID), clés identifiantes retirées et courriels/UUID
masqués avant envoi, et les exceptions réduites à leur type. Sans clés, le
traçage est désactivé et l'application fonctionne à l'identique.


### Coût, latence et plafond dur (AC-12, AC-13)

Chaque appel de modèle d'une séance passe par un compteur
(`observability/budget.py`) : avant l'appel, son coût dans le pire cas (entrée
estimée + `max_output_tokens`) est réservé ; si la réserve dépasse ce qui reste du
plafond (`SESSION_HARD_CAP_EUR`, 0,15 €), l'appel n'a pas lieu et la séance se
termine proprement sur une synthèse construite par le code. Le plafond n'est donc
jamais franchi, même d'un appel. Coût, tokens, appels et latence de la première
réponse sont cumulés dans la table `sessions` (migration `0006`) et jamais
renvoyés à l'élève. Les tarifs (`MODEL_PRICES_USD`) et le change (`EUR_PER_USD`)
sont des réglages : un modèle utilisé sans tarif empêche le démarrage.

### Critères d'acceptation en continu (AC-4, AC-5, AC-12, AC-13)

- **Source de vérité** : `GET /metrics/acceptance` (rôle `admin`, option `since`),
  recalculé depuis le journal et la table `sessions` à chaque lecture. AC-4 est
  rendu **par fiche** (chaque fiche active apparaît, même sans donnée) : une
  hypothèse réfutée par la question discriminante est un faux positif. En dessous
  de `ACCEPTANCE_MIN_SAMPLE` cas, un taux est `insufficient_data`.
- **Affichage Langfuse** : chaque tour pousse ses scores — `ac4_false_positive.<fiche>`,
  `ac5_unclassified`, `diagnostic_label`, `turn_cost_eur`, `turn_latency_ms`,
  `ac13_first_reply_ms`, et au niveau de la séance `ac12_session_cost_eur` et
  `budget_exhausted`. Un tableau de bord Langfuse en fait les moyennes par nom de
  score, donc par fiche pour AC-4.

### Jeux d'évaluation dans Langfuse

```bash
python -m evals.langfuse_datasets --dry-run   # compte les items
python -m evals.langfuse_datasets             # crée ou met à jour les datasets
```

Trois datasets (`eduvance/diagnostic-golden`, `eduvance/source-checker-golden`,
`eduvance/rag-questions`) avec des identifiants d'items stables : relancer met à
jour au lieu de dupliquer. Les fichiers JSONL du dépôt restent la référence ; un
cas contenant un courriel ou un UUID bloque tout l'envoi.

## Interface et parcours (itération 7)

Interface React dans `web/` (Vite + TypeScript, KaTeX, oidc-client-ts). Les trois
modes, la consultation du jumeau (maîtrise estimée et confiance, deux indicateurs
distincts) et la contestation « ce n'est pas ce que j'ai fait ». Aucun coût n'est
jamais affiché.

```bash
cd web
cp .env.example .env.local     # autorité OIDC et client public
npm ci
npm run dev                    # http://localhost:5173, l'API (port 8000) est relayée
npm test && npm run typecheck
npm run build                  # web/dist, servi par l'API sous /app
```

Un seul service côté serveur : si `web/dist` existe (`WEB_DIST` pour un autre
chemin), l'API sert l'interface sous `/app/`. L'image Docker construit l'interface
dans une première étape. Le build utilise des chemins relatifs : il fonctionne
aussi derrière un préfixe (`/api/app/` derrière Caddy).

**Client Keycloak** (realm `eduvance`) : client `eduvance-web`, *public* (pas de
secret), flux standard seulement, PKCE `S256`, et mappeur *Audience* vers
`OIDC_AUDIENCE`, sans quoi l'API refuse le jeton. Le script le crée ou le remet en
conformité (idempotent) ; il lit `KEYCLOAK_ADMIN` et `KEYCLOAK_ADMIN_PASSWORD` :

```bash
python -m eduvance.auth.keycloak_setup --url http://127.0.0.1:8080 --create-realm \
    --redirect http://localhost:5173 --redirect http://localhost:8000/app
```

`--create-realm` crée le realm s'il manque (inscription libre désactivée) et les
rôles de l'API (`twin-writer`, `teacher`, `admin`). Ajouter `--redirect` avec
l'adresse publique en production. Un compte par élève,
créé dans la console Keycloak (mot de passe temporaire, à changer à la première
connexion) : l'identifiant Keycloak (`sub`, un UUID) est l'identifiant de l'élève
dans le jumeau. Aucun nom ne quitte Keycloak.

Après une contestation, la question supplémentaire s'affiche dans « Mon suivi »,
sans encore de réponse possible : l'analyser en « Comprends ton erreur » inscrirait
un échec même pour une réponse juste (ce mode suppose une production fausse).

**Flux SSE** : `POST /sessions/stream` et `POST /sessions/{id}/answer/stream`
renvoient `text/event-stream` : un `progress` par étape au moment où elle commence
(« Je lis ta production… »), puis `turn` (la même charge que la forme JSON) ou
`error` (`status`, `detail`). Un tour commencé va au bout même si le navigateur se
déconnecte ; l'arrêt du serveur attend les tours en cours.

**Mode « Apprends-moi »** : `GET /notions` liste les notions qui ont des exercices.
La banque d'exercices originale est `data/corpus/derivabilite/exercices.md`,
synchronisée par la commande d'ingestion du RAG (elle n'est pas vectorisée) ;
l'exercice est choisi par SQL, l'explication est fondée sur le corpus de cours.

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

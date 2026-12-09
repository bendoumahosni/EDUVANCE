# Image unique, utilisée en développement comme en production.

# Étape 1 : build de l'interface React (servie ensuite par l'API sous /app).
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
# Paramètres publics de connexion (client OIDC sans secret), fixés au build.
ARG VITE_OIDC_AUTHORITY=http://localhost:8080/realms/eduvance
ARG VITE_OIDC_CLIENT_ID=eduvance-web
ENV VITE_OIDC_AUTHORITY=$VITE_OIDC_AUTHORITY VITE_OIDC_CLIENT_ID=$VITE_OIDC_CLIENT_ID
RUN npm run build

# Étape 2 : l'API.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Les dépendances d'abord : couche mise en cache tant que pyproject.toml ne change pas.
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install .

COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY --from=web /web/dist ./web/dist/

# Utilisateur non privilégié : un processus compromis ne doit pas être root.
RUN useradd --create-home --uid 1000 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

CMD ["uvicorn", "eduvance.main:app", "--host", "0.0.0.0", "--port", "8000"]

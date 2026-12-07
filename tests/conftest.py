"""Configuration commune des tests."""

import asyncio
import os
import sys

# psycopg asynchrone ne fonctionne pas avec la boucle Proactor de Windows.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Valeurs minimales pour construire `Settings` sans fichier .env. Aucun appel
# réseau n'est fait avec : l'authentification est remplacée dans les tests.
os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")
os.environ.setdefault("OIDC_ISSUER", "http://keycloak.test/realms/eduvance")
os.environ.setdefault("OIDC_AUDIENCE", "eduvance")

"""Client Keycloak de l'interface (`eduvance-web`), créé ou remis en conformité.

Client public (aucun secret dans le navigateur), flux « authorization code »
avec PKCE S256, et mappeur d'audience vers `OIDC_AUDIENCE` : sans lui, l'API
refuse les jetons de l'interface. Idempotent : relancer ne duplique rien.

Les comptes des élèves ne sont pas créés ici : un mot de passe se saisit dans
la console Keycloak, jamais dans un script.

    python -m eduvance.auth.keycloak_setup \\
        --redirect http://localhost:5173 --redirect http://localhost:8000/app
"""

import argparse
import logging
import os
import sys
from dataclasses import dataclass
from typing import Any

import httpx

from eduvance.auth import roles

logger = logging.getLogger(__name__)

CLIENT_ID = "eduvance-web"
AUDIENCE_MAPPER = "eduvance-audience"
TIMEOUT_SECONDS = 15.0

# Représentation Keycloak : JSON libre dont seules quelques clés nous importent.
Representation = dict[str, Any]


class KeycloakSetupError(Exception):
    """Configuration impossible (realm absent, droits insuffisants…)."""


@dataclass(frozen=True, slots=True)
class SetupReport:
    created: bool
    mapper_created: bool


def _origin(url: str) -> str:
    parts = httpx.URL(url)
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.host}{port}"


def client_representation(redirects: list[str]) -> Representation:
    """Le client attendu. `redirects` : adresses de l'interface (sans /*)."""
    bases = [r.rstrip("/") for r in redirects]
    return {
        "clientId": CLIENT_ID,
        "name": "EDUVANCE — interface",
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": True,
        "standardFlowEnabled": True,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False,
        "redirectUris": [f"{b}/*" for b in bases],
        "webOrigins": sorted({_origin(b) for b in bases}),
        "attributes": {
            "pkce.code.challenge.method": "S256",
            "post.logout.redirect.uris": "##".join(f"{b}/*" for b in bases),
        },
    }


def audience_mapper(audience: str) -> Representation:
    return {
        "name": AUDIENCE_MAPPER,
        "protocol": "openid-connect",
        "protocolMapper": "oidc-audience-mapper",
        "config": {
            "included.client.audience": audience,
            "access.token.claim": "true",
            "id.token.claim": "false",
        },
    }


def admin_token(http: httpx.Client, username: str, password: str) -> str:
    resp = http.post(
        "/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        },
    )
    if resp.status_code != 200:
        raise KeycloakSetupError("Connexion administrateur refusée par Keycloak.")
    token: str = resp.json()["access_token"]
    return token


API_ROLES = (roles.TWIN_WRITER, roles.TEACHER, roles.ADMIN)


def ensure_realm(http: httpx.Client, realm: str) -> bool:
    """Crée le realm s'il manque, puis les rôles de realm que l'API reconnaît.
    Renvoie True si le realm a été créé. Inscription libre désactivée : les
    comptes des élèves sont créés par l'enseignant ou l'administrateur."""
    created = http.get(f"/admin/realms/{realm}").status_code == 404
    if created:
        http.post(
            "/admin/realms",
            json={
                "realm": realm,
                "enabled": True,
                "registrationAllowed": False,
                "loginWithEmailAllowed": False,
                "sslRequired": "external",
            },
        ).raise_for_status()
    for role in API_ROLES:
        if http.get(f"/admin/realms/{realm}/roles/{role}").status_code == 404:
            http.post(
                f"/admin/realms/{realm}/roles", json={"name": role}
            ).raise_for_status()
    return created


def ensure_web_client(
    http: httpx.Client, *, realm: str, audience: str, redirects: list[str]
) -> SetupReport:
    """Crée le client ou remet sa configuration à l'attendu ; idem du mappeur.
    `http` porte déjà le jeton administrateur."""
    base = f"/admin/realms/{realm}"
    if http.get(base).status_code == 404:
        raise KeycloakSetupError(f"Realm « {realm} » introuvable.")
    wanted = client_representation(redirects)
    found = http.get(f"{base}/clients", params={"clientId": CLIENT_ID})
    found.raise_for_status()
    existing: list[Representation] = found.json()
    created = not existing
    if created:
        http.post(f"{base}/clients", json=wanted).raise_for_status()
        existing = http.get(f"{base}/clients", params={"clientId": CLIENT_ID}).json()
    uuid = existing[0]["id"]
    if not created:
        http.put(f"{base}/clients/{uuid}", json=existing[0] | wanted).raise_for_status()

    mappers_url = f"{base}/clients/{uuid}/protocol-mappers/models"
    mappers: list[Representation] = http.get(mappers_url).json()
    mapper = audience_mapper(audience)
    current = next((m for m in mappers if m.get("name") == AUDIENCE_MAPPER), None)
    if current is None:
        http.post(mappers_url, json=mapper).raise_for_status()
    else:
        http.put(
            f"{mappers_url}/{current['id']}", json=current | mapper
        ).raise_for_status()
    return SetupReport(created=created, mapper_created=current is None)


def _main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--url", default=os.environ.get("KEYCLOAK_URL", "http://localhost:8080")
    )
    parser.add_argument("--realm", default=os.environ.get("KEYCLOAK_REALM", "eduvance"))
    parser.add_argument(
        "--audience", default=os.environ.get("OIDC_AUDIENCE", "eduvance")
    )
    parser.add_argument(
        "--redirect",
        action="append",
        required=True,
        help="Adresse de l'interface (répéter l'option pour chaque adresse).",
    )
    parser.add_argument(
        "--create-realm",
        action="store_true",
        help="Créer le realm (et les rôles de l'API) s'il n'existe pas.",
    )
    args = parser.parse_args(argv)
    username = os.environ.get("KEYCLOAK_ADMIN")
    password = os.environ.get("KEYCLOAK_ADMIN_PASSWORD")
    if not username or not password:
        logger.error("KEYCLOAK_ADMIN et KEYCLOAK_ADMIN_PASSWORD sont requis.")
        return 2
    try:
        with httpx.Client(base_url=args.url, timeout=TIMEOUT_SECONDS) as http:
            token = admin_token(http, username, password)
            http.headers["Authorization"] = f"Bearer {token}"
            if args.create_realm and ensure_realm(http, args.realm):
                logger.info("Realm %s créé.", args.realm)
            report = ensure_web_client(
                http, realm=args.realm, audience=args.audience, redirects=args.redirect
            )
    except (KeycloakSetupError, httpx.HTTPError) as exc:
        logger.error("Configuration du client %s impossible : %s", CLIENT_ID, exc)
        return 1
    logger.info(
        "Client %s %s ; mappeur d'audience %s.",
        CLIENT_ID,
        "créé" if report.created else "mis à jour",
        "créé" if report.mapper_created else "mis à jour",
    )
    return 0


if __name__ == "__main__":
    sys.exit(_main())

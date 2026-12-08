"""Client Keycloak de l'interface : public, PKCE, audience de l'API, idempotent."""

import json
from typing import Any

import httpx
import pytest

from eduvance.auth.keycloak_setup import (
    API_ROLES,
    AUDIENCE_MAPPER,
    CLIENT_ID,
    KeycloakSetupError,
    client_representation,
    ensure_realm,
    ensure_web_client,
)

REDIRECTS = ["http://localhost:5173", "http://localhost:8000/app/"]


class FakeKeycloak:
    """Le strict nécessaire de l'API d'administration, en mémoire."""

    def __init__(self, realm: str | None = "eduvance") -> None:
        self.realm = realm
        self.realm_settings: dict[str, Any] = {}
        self.roles: list[str] = []
        self.clients: list[dict[str, Any]] = []
        self.mappers: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        if path == "/admin/realms" and method == "POST":
            self.realm, self.realm_settings = body["realm"], body
            return httpx.Response(201)
        base = f"/admin/realms/{self.realm}"
        if self.realm is None or not path.startswith(base):
            return httpx.Response(404)
        rest = path[len(base) :]
        if rest.startswith("/roles/") and method == "GET":
            found = rest.removeprefix("/roles/") in self.roles
            return httpx.Response(200 if found else 404, json={})
        if rest == "/roles" and method == "POST":
            self.roles.append(body["name"])
            return httpx.Response(201)
        if rest == "" and method == "GET":
            return httpx.Response(200, json={"realm": self.realm})
        if rest == "/clients" and method == "GET":
            wanted = request.url.params.get("clientId")
            return httpx.Response(
                200, json=[c for c in self.clients if c["clientId"] == wanted]
            )
        if rest == "/clients" and method == "POST":
            self.clients.append(body | {"id": f"uuid-{len(self.clients)}"})
            return httpx.Response(201)
        if rest.startswith("/clients/") and rest.endswith("/models"):
            if method == "GET":
                return httpx.Response(200, json=self.mappers)
            self.mappers.append(body | {"id": f"m-{len(self.mappers)}"})
            return httpx.Response(201)
        if "/protocol-mappers/models/" in rest and method == "PUT":
            self.mappers = [body if m["id"] == body["id"] else m for m in self.mappers]
            return httpx.Response(204)
        if rest.startswith("/clients/") and method == "PUT":
            self.clients = [body if c["id"] == body["id"] else c for c in self.clients]
            return httpx.Response(204)
        return httpx.Response(405)


def _client(fake: FakeKeycloak) -> httpx.Client:
    return httpx.Client(
        base_url="http://keycloak", transport=httpx.MockTransport(fake.handler)
    )


def test_the_web_client_is_public_with_pkce_and_no_password_grant() -> None:
    wanted = client_representation(REDIRECTS)
    assert wanted["publicClient"] is True
    assert wanted["attributes"]["pkce.code.challenge.method"] == "S256"
    assert not wanted["directAccessGrantsEnabled"]
    assert not wanted["implicitFlowEnabled"]
    assert wanted["redirectUris"] == [
        "http://localhost:5173/*",
        "http://localhost:8000/app/*",
    ]
    assert wanted["webOrigins"] == ["http://localhost:5173", "http://localhost:8000"]


def test_setup_creates_then_is_idempotent() -> None:
    fake = FakeKeycloak()
    with _client(fake) as http:
        first = ensure_web_client(
            http, realm="eduvance", audience="eduvance", redirects=REDIRECTS
        )
        fake.clients[0]["publicClient"] = False  # dérive manuelle dans la console
        again = ensure_web_client(
            http, realm="eduvance", audience="eduvance", redirects=REDIRECTS
        )
    assert (first.created, first.mapper_created) == (True, True)
    assert (again.created, again.mapper_created) == (False, False)
    assert [c["clientId"] for c in fake.clients] == [CLIENT_ID]
    assert fake.clients[0]["publicClient"] is True  # remis en conformité
    [mapper] = fake.mappers
    assert mapper["name"] == AUDIENCE_MAPPER
    assert mapper["config"]["included.client.audience"] == "eduvance"


def test_an_unknown_realm_is_reported() -> None:
    with (
        _client(FakeKeycloak(realm="autre")) as http,
        pytest.raises(KeycloakSetupError),
    ):
        ensure_web_client(
            http, realm="eduvance", audience="eduvance", redirects=REDIRECTS
        )


def test_a_missing_realm_is_created_with_the_api_roles_once() -> None:
    fake = FakeKeycloak(realm=None)
    with _client(fake) as http:
        assert ensure_realm(http, "eduvance") is True
        assert ensure_realm(http, "eduvance") is False
        report = ensure_web_client(
            http, realm="eduvance", audience="eduvance", redirects=REDIRECTS
        )
    assert report.created
    assert sorted(fake.roles) == sorted(API_ROLES)
    # Pas d'inscription libre : les comptes des élèves sont créés pour eux.
    assert fake.realm_settings["registrationAllowed"] is False

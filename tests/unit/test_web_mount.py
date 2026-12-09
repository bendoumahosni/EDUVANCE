"""L'interface est servie par l'API elle-même, sous /app (un seul service)."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from eduvance.main import mount_web


def test_built_interface_is_served_under_app(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<div id=root></div>", encoding="utf-8")
    app = FastAPI()
    mount_web(app, tmp_path)
    with TestClient(app) as client:
        resp = client.get("/app/")
    assert resp.status_code == 200
    assert "id=root" in resp.text


def test_without_a_build_the_api_serves_alone(tmp_path: Path) -> None:
    app = FastAPI()
    mount_web(app, tmp_path / "absent")
    with TestClient(app) as client:
        assert client.get("/app/").status_code == 404

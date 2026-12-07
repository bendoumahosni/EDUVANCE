"""Journal `events` : append-only, idempotence, mise à jour de la projection."""

import uuid

import httpx
import psycopg
import pytest

from eduvance.db.pool import DictPool
from tests.factories import event_body
from tests.integration.conftest import AsPrincipal

WRITER = ("service", "twin-writer", "teacher")


async def test_post_event_updates_twin(
    client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    as_principal(*WRITER)
    student = uuid.uuid4()

    resp = await client.post("/events", json=event_body(student_id=student))
    assert resp.status_code == 201, resp.text
    assert resp.json()["seq"] > 0

    twin = (await client.get(f"/twin/{student}")).json()
    [notion] = twin["notions"]
    assert notion["notion_id"] == "derivabilite-point"
    assert notion["estimate"] == pytest.approx(2 / 3, abs=1e-6)
    assert notion["confidence"] == pytest.approx(0.25)
    assert notion["evidence"]["event_count"] == 1


async def test_empty_twin_is_valid(
    client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    student = uuid.uuid4()
    as_principal(str(student))  # l'élève lit son propre jumeau
    resp = await client.get(f"/twin/{student}")
    assert resp.status_code == 200
    assert resp.json() == {"student_id": str(student), "notions": []}


async def test_resubmission_is_idempotent(
    client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    as_principal(*WRITER)
    student = uuid.uuid4()
    body = event_body(student_id=student)

    first = await client.post("/events", json=body)
    again = await client.post("/events", json=body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()

    twin = (await client.get(f"/twin/{student}")).json()
    assert twin["notions"][0]["evidence"]["event_count"] == 1


async def test_same_id_different_content_is_conflict(
    client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    as_principal(*WRITER)
    student = uuid.uuid4()
    event_id = uuid.uuid4()
    await client.post("/events", json=event_body(student_id=student, event_id=event_id))

    resp = await client.post(
        "/events",
        json=event_body(student_id=student, event_id=event_id, outcome="failure"),
    )
    assert resp.status_code == 409


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE events SET source = 'falsifié' WHERE student_id = %s",
        "DELETE FROM events WHERE student_id = %s",
    ],
)
async def test_journal_rejects_update_and_delete(
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    statement: str,
) -> None:
    as_principal(*WRITER)
    student = uuid.uuid4()
    await client.post("/events", json=event_body(student_id=student))

    async with pool.connection() as conn:
        with pytest.raises(psycopg.errors.RestrictViolation):
            await conn.execute(statement, (student,))
        cur = await conn.execute(
            "SELECT count(*) AS n FROM events WHERE student_id = %s", (student,)
        )
        assert (await cur.fetchone()) == {"n": 1}


async def test_journal_rejects_truncate(pool: DictPool) -> None:
    async with pool.connection() as conn:
        with pytest.raises(psycopg.errors.RestrictViolation):
            await conn.execute("TRUNCATE events")

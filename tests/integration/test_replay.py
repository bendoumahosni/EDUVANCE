"""Test de rejeu (AC-9) : effacer la projection, la recalculer depuis le journal
seul, retrouver exactement le même état."""

import random
import uuid

import httpx

from eduvance.db.pool import DictPool
from tests.factories import event_body
from tests.integration.conftest import AsPrincipal

NOTIONS = ["derivabilite-point", "derivee-composee", "sens-de-variation"]


def _random_body(student: uuid.UUID, minutes: int) -> dict[str, object]:
    kind = random.choice(
        [
            "solve",
            "explain",
            "defend",
            "teach",
            "transfer",
            "retention",
            "dispute",
            "assisted",
        ]
    )
    outcome = None if kind == "dispute" else random.choice(["success", "failure"])
    misconception = None
    if outcome == "failure" and random.random() < 0.5:
        misconception = "DER-001"
    return event_body(
        student_id=student,
        kind=kind,
        outcome=outcome,
        notion_id=random.choice(NOTIONS),
        # Des dates en désordre et des ex æquo : le rejeu doit s'en moquer.
        minutes=minutes % 7,
        misconception=misconception,
    )


async def _snapshot(pool: DictPool, student: uuid.UUID) -> list[dict[str, object]]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM mastery WHERE student_id = %s ORDER BY notion_id",
            (student,),
        )
        return list(await cur.fetchall())


async def test_rebuild_reproduces_live_projection_exactly(
    client: httpx.AsyncClient, as_principal: AsPrincipal, pool: DictPool
) -> None:
    as_principal("ops", "twin-writer", "admin", "teacher")
    student, other = uuid.uuid4(), uuid.uuid4()
    random.seed(20261207)

    for i in range(60):
        resp = await client.post("/events", json=_random_body(student, i))
        assert resp.status_code == 201, resp.text
    await client.post("/events", json=event_body(student_id=other))

    live = await _snapshot(pool, student)
    other_before = await _snapshot(pool, other)
    assert len(live) == len(NOTIONS)

    # Effacer la projection de l'élève, puis la recalculer depuis le journal.
    async with pool.connection() as conn:
        await conn.execute("DELETE FROM mastery WHERE student_id = %s", (student,))
    assert await _snapshot(pool, student) == []

    resp = await client.post(f"/twin/{student}/rebuild")
    assert resp.status_code == 200, resp.text

    assert await _snapshot(pool, student) == live
    # Le recalcul d'un élève ne touche pas aux autres.
    assert await _snapshot(pool, other) == other_before


async def test_rebuild_is_idempotent_and_matches_api(
    client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    as_principal("ops", "twin-writer", "admin", "teacher")
    student = uuid.uuid4()
    for i in range(10):
        await client.post("/events", json=_random_body(student, i))

    before = (await client.get(f"/twin/{student}")).json()
    first = (await client.post(f"/twin/{student}/rebuild")).json()
    second = (await client.post(f"/twin/{student}/rebuild")).json()
    assert before == first == second

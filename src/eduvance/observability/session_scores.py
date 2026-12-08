"""Scores Langfuse d'un tour de séance : AC-4, AC-5, AC-12 et AC-13 en continu.

Chaque tour pousse ses scores ; les tableaux de bord Langfuse en font des
moyennes par nom de score. Les faux positifs sont poussés **par fiche**
(`ac4_false_positive.DER-001`) : une moyenne globale cacherait exactement la
fiche qui dysfonctionne (cahier §6.2). Les codes viennent des événements, donc
de la base : aucune fiche n'est nommée dans le code (invariant 2).

La source de vérité reste le journal et la table `sessions` (voir
`services/acceptance_metrics.py`) : ces scores n'en sont que l'affichage.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from eduvance.observability.budget import Usage
from eduvance.observability.tracing import Tracer


def report_turn(
    tracer: Tracer,
    *,
    session_id: str,
    planned_events: Sequence[Mapping[str, Any]],
    usage: Usage,
    latency_ms: int,
    session_cost_eur: float,
    budget_exhausted: bool,
    first_turn: bool,
) -> None:
    if not tracer.enabled:
        return
    tracer.score_trace("turn_cost_eur", round(usage.cost_eur, 6))
    tracer.score_trace("turn_latency_ms", latency_ms)
    if first_turn:
        # AC-13 : latence de la première réponse utile.
        tracer.score_trace("ac13_first_reply_ms", latency_ms)
    for event in planned_events:
        if event["key"] == "diagnosis":
            label = event["misconception"] or "unclassified"
            tracer.score_trace("diagnostic_label", label, categorical=True)
            # AC-5 : moyenne de ce score = taux d'abstention.
            tracer.score_trace("ac5_unclassified", 0 if event["misconception"] else 1)
        elif event["key"] == "discrimination":
            payload = event["payload"]
            refuted = 1 if payload.get("status") == "refuted" else 0
            # AC-4 : la question discriminante réfute la fiche = faux positif.
            tracer.score_trace(f"ac4_false_positive.{payload['hypothesis']}", refuted)
    # AC-12 : coût cumulé de la séance, remplacé à chaque tour.
    tracer.score_session(
        session_id, "ac12_session_cost_eur", round(session_cost_eur, 6)
    )
    if budget_exhausted:
        tracer.score_session(session_id, "budget_exhausted", 1)

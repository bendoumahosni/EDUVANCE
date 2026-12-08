"""Ports du graphe de séance : ce qu'il attend, sans dépendre des services.

Le graphe n'importe aucun service (AC-7) : l'implémentation du Source Checker
est injectée à la construction.
"""

from typing import Protocol

from eduvance.agents.session.state import AssertionReview


class ContentChecker(Protocol):
    """Source Checker : extrait les assertions d'un contenu importé et vérifie
    les calculables. Les conceptuelles reviennent avec le verdict `pending`."""

    source: str

    async def check(self, *, statement: str, content: str) -> list[AssertionReview]: ...

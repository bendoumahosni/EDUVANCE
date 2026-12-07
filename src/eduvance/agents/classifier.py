"""Interface commune des appels de modèle à sortie structurée.

Les agents ne connaissent ni le fournisseur ni la clé : ils reçoivent un
`StructuredClassifier`, que les tests remplacent par un double déterministe.
"""

from collections.abc import Sequence
from typing import Protocol

from langchain_core.messages import BaseMessage
from pydantic import BaseModel


class StructuredClassifier(Protocol):
    """Appelle un modèle et renvoie une instance de `schema`."""

    async def __call__(
        self, messages: Sequence[BaseMessage], schema: type[BaseModel]
    ) -> BaseModel: ...

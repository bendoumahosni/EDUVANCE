"""Classifieur structuré adossé à l'API OpenAI."""

from collections.abc import Sequence

from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from eduvance.agents.diagnostic.schemas import DiagnosticOutputError


class OpenAIClassifier:
    """Sortie structurée en mode strict (schéma JSON imposé par l'API).

    Plafonds par appel : tokens de sortie, durée, une seule nouvelle tentative.
    """

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        max_output_tokens: int,
        timeout_seconds: float,
    ) -> None:
        self.model = model
        self._llm = ChatOpenAI(
            model=model,
            api_key=SecretStr(api_key),
            max_completion_tokens=max_output_tokens,
            timeout=timeout_seconds,
            max_retries=1,
        )

    async def __call__(
        self, messages: Sequence[BaseMessage], schema: type[BaseModel]
    ) -> BaseModel:
        runnable = self._llm.with_structured_output(
            schema, method="json_schema", strict=True
        )
        result = await runnable.ainvoke(list(messages))
        if not isinstance(result, schema):
            raise DiagnosticOutputError("Sortie structurée absente ou invalide.")
        return result

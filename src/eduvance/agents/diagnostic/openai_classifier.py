"""Classifieur structuré adossé à l'API OpenAI."""

from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from eduvance.agents.diagnostic.schemas import DiagnosticOutputError
from eduvance.observability.budget import charge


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
        callbacks: Sequence[BaseCallbackHandler] = (),
    ) -> None:
        self.model = model
        self._max_output_tokens = max_output_tokens
        # Traçage : chaque appel devient une génération (invite, sortie, tokens).
        self._callbacks = list(callbacks)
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
            schema, method="json_schema", strict=True, include_raw=True
        )

        async def call() -> tuple[dict[str, Any], tuple[int, int] | None]:
            # Any : sortie brute de LangChain (raw, parsed, parsing_error).
            result: dict[str, Any] = await runnable.ainvoke(
                list(messages), config={"callbacks": self._callbacks}
            )
            usage = getattr(result.get("raw"), "usage_metadata", None)
            tokens = (usage["input_tokens"], usage["output_tokens"]) if usage else None
            return result, tokens

        # Plafond dur (AC-12) : réserve du pire cas avant l'appel, coût réel après.
        result = await charge(
            self.model,
            sum(len(str(m.content)) for m in messages),
            self._max_output_tokens,
            call,
        )
        parsed = result.get("parsed")
        if result.get("parsing_error") is not None or not isinstance(parsed, schema):
            raise DiagnosticOutputError("Sortie structurée absente ou invalide.")
        return parsed

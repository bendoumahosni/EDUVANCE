"""Traçage Langfuse des agents et du pipeline RAG (itération 6).

Une façade unique, `Tracer`, injectée par le `lifespan` : les agents ne
connaissent pas Langfuse. Sans clés, le traceur est inactif et l'application
fonctionne à l'identique.

Les traces partent vers un service tiers : jamais d'identifiant d'élève
(invariant 5). Trois barrières :
1. l'état des graphes n'en contient pas (agents/session/state.py) ;
2. la séance n'apparaît que sous un pseudonyme (empreinte de son UUID), et
   `user_id` n'est jamais renseigné ;
3. `redact` est appliqué par le client à toute entrée, sortie et métadonnée :
   il retire les clés identifiantes et masque courriels et UUID.
"""

import dataclasses
import hashlib
import logging
import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from typing import Any, Literal, Protocol

from langchain_core.callbacks import BaseCallbackHandler

logger = logging.getLogger(__name__)

ObservationType = Literal[
    "span", "agent", "tool", "chain", "retriever", "generation", "embedding"
]

# Clés retirées partout, à toute profondeur (comparaison sans casse).
IDENTIFYING_KEYS = frozenset(
    {
        "student_id",
        "user_id",
        "email",
        "sub",
        "principal",
        "authorization",
        "token",
        "access_token",
        "id_token",
    }
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


def redact(data: Any) -> Any:
    """Copie de `data` sans identifiant ; appliqué par le client Langfuse."""
    if isinstance(data, str):
        return _UUID.sub("[uuid]", _EMAIL.sub("[courriel]", data))
    if isinstance(data, Mapping):
        return {
            k: redact(v)
            for k, v in data.items()
            if not (isinstance(k, str) and k.lower() in IDENTIFYING_KEYS)
        }
    if isinstance(data, list | tuple):
        return [redact(v) for v in data]
    return data


def as_output(value: Any) -> Any:
    """Forme sérialisable d'un résultat d'agent (dataclass, Pydantic, valeur)."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    dump = getattr(value, "model_dump", None)
    return dump() if callable(dump) else value


def session_pseudonym(session_id: str) -> str:
    """Pseudonyme stable d'une séance : regroupe ses tours dans Langfuse sans
    exposer l'UUID stocké en base."""
    return "s-" + hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]


class Observation(Protocol):
    def update(self, **kwargs: Any) -> Any: ...


class _NoObservation:
    def update(self, **kwargs: Any) -> "_NoObservation":
        return self


class Tracer:
    """Traceur inactif par défaut ; actif avec un client Langfuse."""

    def __init__(
        self,
        client: Any = None,  # Any : langfuse.Langfuse, importé seulement s'il est actif
        public_key: str | None = None,
    ) -> None:
        self._client = client
        self._public_key = public_key

    @property
    def enabled(self) -> bool:
        return self._client is not None

    @contextmanager
    def trace(
        self,
        name: str,
        *,
        session_id: str | None = None,
        tags: Sequence[str] = (),
        metadata: Mapping[str, str] | None = None,
        input: Any = None,
    ) -> Iterator[Observation]:
        """Racine d'une trace : un tour de séance, une requête."""
        if self._client is None:
            yield _NoObservation()
            return
        from langfuse import propagate_attributes

        with ExitStack() as stack:
            root = stack.enter_context(
                self._client.start_as_current_observation(
                    name=name, as_type="span", input=input
                )
            )
            stack.enter_context(
                propagate_attributes(
                    session_id=session_pseudonym(session_id) if session_id else None,
                    tags=list(tags),
                    trace_name=name,
                    metadata=dict(metadata or {}),
                )
            )
            with self._contained(root, stack):
                yield root

    @contextmanager
    def observe(
        self,
        name: str,
        *,
        as_type: ObservationType = "span",
        input: Any = None,
        metadata: Mapping[str, Any] | None = None,
        model: str | None = None,
    ) -> Iterator[Observation]:
        """Étape d'une trace (agent, outil, recherche), enfant de l'étape courante."""
        if self._client is None:
            yield _NoObservation()
            return
        with ExitStack() as stack:
            observation = stack.enter_context(
                self._client.start_as_current_observation(
                    name=name,
                    as_type=as_type,
                    input=input,
                    metadata=dict(metadata) if metadata else None,
                    model=model,
                )
            )
            with self._contained(observation, stack):
                yield observation

    @staticmethod
    @contextmanager
    def _contained(observation: Observation, stack: ExitStack) -> Iterator[None]:
        """Une exception ne traverse jamais le span : OpenTelemetry l'y
        enregistrerait avec son message et sa pile, qui peuvent citer le
        contenu analysé. On note le type seul, on ferme le span, on relance."""
        try:
            yield
        except BaseException as exc:
            observation.update(level="ERROR", status_message=type(exc).__name__)
            stack.close()
            raise

    def score_trace(
        self, name: str, value: float | str, *, categorical: bool = False
    ) -> None:
        """Score de la trace courante (un tour de séance)."""
        if self._client is None:
            return
        self._client.score_current_trace(
            name=name,
            value=value,
            data_type="CATEGORICAL" if categorical else "NUMERIC",
        )

    def score_session(self, session_id: str, name: str, value: float) -> None:
        """Score de la séance, remplacé à chaque tour (identifiant stable)."""
        if self._client is None:
            return
        pseudonym = session_pseudonym(session_id)
        self._client.create_score(
            name=name,
            value=value,
            session_id=pseudonym,
            score_id=f"{pseudonym}-{name}",
            data_type="NUMERIC",
        )

    def langchain_callbacks(self) -> list[BaseCallbackHandler]:
        """Gestionnaires à passer aux appels de modèle : générations, tokens."""
        if self._client is None:
            return []
        from langfuse.langchain import CallbackHandler

        return [CallbackHandler(public_key=self._public_key)]

    def flush(self) -> None:
        if self._client is not None:
            self._client.flush()

    def shutdown(self) -> None:
        if self._client is not None:
            try:
                self._client.shutdown()
            except Exception:
                logger.exception("Arrêt du traceur Langfuse en échec.")


_STATUS = "langfuse.observation.status_message"


def _mask_status_messages(*, params: Any) -> Any:
    """Message d'erreur posé par le gestionnaire LangChain : réduit à son
    début (type d'erreur, code), sans courriel ni UUID."""
    from langfuse.types import MaskOtelSpansResult, OtelSpanPatch

    patches = {}
    for identifier, span in params.spans.items():
        message = span.attributes.get(_STATUS)
        if isinstance(message, str):
            short = redact(message.splitlines()[0] if message else "")[:120]
            if short != message:
                patches[identifier] = OtelSpanPatch(set_attributes={_STATUS: short})
    return MaskOtelSpansResult(span_patches=patches)


def build_tracer(
    *,
    public_key: str | None,
    secret_key: str | None,
    base_url: str,
    environment: str,
    release: str,
) -> Tracer:
    """Traceur actif si les deux clés sont présentes, inactif sinon."""
    if not (public_key and secret_key):
        logger.info("Langfuse non configuré : traçage désactivé.")
        return Tracer()
    from langfuse import Langfuse

    client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=base_url,
        environment=environment,
        release=release,
        mask=lambda *, data, **_: redact(data),
        mask_otel_spans=_mask_status_messages,
    )
    logger.info("Traçage Langfuse actif (%s).", environment)
    return Tracer(client, public_key)

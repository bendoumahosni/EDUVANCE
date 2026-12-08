"""Configuration centralisée : aucun `os.environ` ailleurs dans le code."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Préfixe public sous lequel l'API est servie ("/api" derrière Caddy).
    root_path: str = ""
    # Origines autorisées depuis un navigateur. Vide en production (même
    # origine derrière Caddy) ; jamais "*".
    cors_origins: list[str] = []

    database_url: str

    # --- Fournisseur d'identité (OIDC / Keycloak) ---
    oidc_issuer: str
    oidc_audience: str
    # En local avec Docker, l'émetteur est joignable sur "localhost" depuis le
    # PC mais sur "keycloak" depuis le conteneur : d'où cette variable distincte.
    oidc_jwks_url: str | None = None

    # --- Diagnostic (itération 2) ---
    # Sans clé, l'endpoint /diagnostics répond 503 ; le reste de l'API sert.
    openai_api_key: str | None = None
    diagnostic_model: str = "gpt-6-luna"
    # Plafonds par appel (invariant 12) : jamais d'opération modèle non bornée.
    # Les tokens de raisonnement comptent dans ce plafond : à 600, un modèle à
    # raisonnement l'épuisait avant d'écrire sa réponse (évaluation du 7/12).
    diagnostic_max_output_tokens: int = 2000
    diagnostic_timeout_seconds: float = 30.0
    # Sous ce seuil, une étiquette de fiche devient « unclassified ».
    diagnostic_abstention_threshold: float = 0.5

    # --- Tuteur (itération 3) ---
    tutor_timeout_seconds: float = 30.0
    # Sous ce seuil, un verdict tranché devient « unclear ».
    tutor_verdict_threshold: float = 0.6

    # --- Source Checker, mode « Comprends cette réponse » (itération 4) ---
    # Cahier §11.4 : au plus un appel de modèle frontière par séance, réservé à
    # l'analyse d'un contenu importé. Modèle distinct, réglable à part.
    source_checker_model: str = "gpt-6-luna"
    source_checker_max_output_tokens: int = 4000
    source_checker_timeout_seconds: float = 60.0
    # Au-delà, l'extraction est tronquée (et journalisée comme telle).
    source_checker_max_assertions: int = 6
    # Chaque calcul SymPy est borné : au-delà, l'assertion est non vérifiable.
    symbolic_timeout_seconds: float = 5.0

    # --- RAG sur le corpus de cours (itération 5) ---
    # Seul usage du RAG : le cours (invariant 11). 1536 dimensions, fixées par
    # la migration 0005.
    rag_chapter: str = "derivabilite"
    rag_embedding_model: str = "text-embedding-3-small"
    rag_embedding_timeout_seconds: float = 20.0
    rag_max_query_chars: int = 500
    rag_candidates: int = 20
    rag_rerank_model: str = "gpt-6-luna"
    rag_rerank_candidates: int = 10
    rag_rerank_max_output_tokens: int = 2000
    rag_rerank_timeout_seconds: float = 30.0

    pool_min_size: int = 2
    pool_max_size: int = 10
    pool_timeout_seconds: int = 30
    log_level: str = "INFO"

    @property
    def jwks_url(self) -> str:
        """URL des clés publiques, dérivée de l'émetteur si non fournie."""
        if self.oidc_jwks_url:
            return self.oidc_jwks_url
        return f"{self.oidc_issuer}/protocol/openid-connect/certs"


@lru_cache
def get_settings() -> Settings:
    """Instance unique, construite au premier appel (pas à l'import)."""
    return Settings()  # type: ignore[call-arg]  # valeurs lues dans l'environnement

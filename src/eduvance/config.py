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
    diagnostic_max_output_tokens: int = 600
    diagnostic_timeout_seconds: float = 30.0
    # Sous ce seuil, une étiquette de fiche devient « unclassified ».
    diagnostic_abstention_threshold: float = 0.5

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

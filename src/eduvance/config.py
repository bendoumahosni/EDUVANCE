"""Configuration centralisée : aucun `os.environ` ailleurs dans le code."""

from functools import lru_cache
from typing import Literal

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
    # Build de l'interface (web/dist), servi sous /app s'il existe : un seul
    # service côté serveur.
    web_dist: str = "web/dist"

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
    # Mode « Apprends-moi » : recherche utilisée pour fonder l'explication.
    # L'évaluation de l'itération 5 : le reranking améliore le recall@5, pas
    # l'hybride.
    rag_session_mode: Literal["vector", "lexical", "hybrid", "rerank"] = "rerank"

    # --- Coût par séance (itération 6, AC-12, cahier §11) ---
    # Cible et plafond dur, en euros. Au-delà du plafond, la séance se termine
    # proprement avec une synthèse.
    session_target_cost_eur: float = 0.112
    session_hard_cap_eur: float = 0.15
    # Tarifs en dollars par million de tokens [entrée, sortie]. Relevés dans
    # Langfuse le 8/12/2026 : à revérifier à chaque changement de modèle. Un
    # modèle utilisé sans tarif empêche le démarrage (coût non bornable).
    model_prices_usd: dict[str, list[float]] = {
        "gpt-6-luna": [0.10, 0.50],
        "text-embedding-3-small": [0.02, 0.0],
    }
    # Hypothèse de change, à réviser (le budget du cahier est en euros).
    eur_per_usd: float = 0.86
    # AC-13 : latence de la première réponse utile, au 90e centile.
    first_reply_p90_ms: int = 4000
    # AC-4 : faux positifs du Diagnostic, par fiche (cahier §15).
    ac4_max_false_positive_rate: float = 0.15
    # AC-6 : alerte si le taux de contestation d'une fiche dépasse ce seuil.
    ac6_max_dispute_rate: float = 0.20
    # AC-5 : taux d'abstention attendu, bornes incluses.
    ac5_min_unclassified_rate: float = 0.10
    ac5_max_unclassified_rate: float = 0.40
    # En dessous de cet effectif, un taux n'est pas jugé (« insufficient_data »).
    acceptance_min_sample: int = 10

    # --- Observabilité Langfuse (itération 6) ---
    # Sans les deux clés, le traçage est désactivé et rien ne part.
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_environment: str = "development"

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

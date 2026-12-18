"""Application settings loaded from environment variables and .env files."""

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL

_DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me-0123456789"  # noqa: S105


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    PROD = "prod"


class Settings(BaseSettings):
    """All runtime configuration. Field names map to upper-case env vars."""

    # Later files win: backend/.env overrides the repo-root .env.
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Environment = Environment.LOCAL
    app_name: str = "Crumbie API"
    log_level: str = "INFO"
    log_json: bool = True

    # Database. The URL is built from parts so a changed port only needs one edit.
    postgres_user: str = "crumbie"
    postgres_password: SecretStr = SecretStr("crumbie")
    postgres_db: str = "crumbie"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_test_db: str | None = None  # defaults to "<postgres_db>_test"

    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_timeout_seconds: int = Field(default=30, ge=1)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_connect_timeout_seconds: int = Field(default=5, ge=1)
    db_statement_timeout_ms: int = Field(default=15000, ge=0)

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    business_timezone: str = "Asia/Seoul"

    # Auth (DECISIONS.md D-03, D-04, S3-*)
    jwt_secret: SecretStr = SecretStr(_DEV_JWT_SECRET)
    access_token_ttl_minutes: int = Field(default=15, ge=1)
    refresh_token_ttl_days: int = Field(default=14, ge=1)
    cookie_secure: bool = False  # True behind HTTPS (prod)
    password_min_length: int = Field(default=8, ge=8)
    password_max_length: int = Field(default=128, le=1024)
    login_max_failures: int = Field(default=5, ge=1)
    login_failure_window_minutes: int = Field(default=10, ge=1)
    login_lock_minutes: int = Field(default=10, ge=1)
    email_verification_ttl_hours: int = Field(default=24, ge=1)

    # Mail (Mailpit in development)
    mail_backend: Literal["smtp", "memory"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_timeout_seconds: int = Field(default=10, ge=1)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    smtp_ssl: bool = False
    mail_from: str = "no-reply@crumbie.local"
    frontend_base_url: str = "http://localhost:3000"

    # Files (step 7, DECISIONS.md D-10, S7-*). Keys are opaque; the local folder is a Docker volume.
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "./data/storage"
    photo_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    photo_max_side_px: int = Field(default=8000, ge=256)  # reject larger uploads
    photo_stored_side_px: int = Field(default=2048, ge=256)  # stored copy is scaled down to this
    photo_thumbnail_side_px: int = Field(default=400, ge=64)
    photos_per_upload: int = Field(default=10, ge=1, le=30)
    file_url_ttl_seconds: int = Field(default=900, ge=30)  # signed image URL lifetime
    share_link_default_days: int = Field(default=7, ge=1)
    share_link_max_days: int = Field(default=30, ge=1)

    # Medical documents (step 9, NFR-007, DECISIONS.md S9-*). Originals are temporary.
    document_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    document_ttl_minutes: int = Field(default=60, ge=1)  # unreviewed drafts are deleted after this
    ocr_min_confidence: float = Field(default=0.6, ge=0, le=1)  # below: ask before sending out
    cleanup_interval_seconds: int = Field(default=300, ge=0)  # 0 = no background cleanup
    health_pdf_max_days: int = Field(default=366, ge=1)

    # AI (step 5, DECISIONS.md D-05, S5-*)
    # auto = OpenAI when OPENAI_API_KEY is set, otherwise the offline fake provider.
    llm_provider: Literal["auto", "openai", "fake"] = "auto"
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None
    llm_model_fast: str = "gpt-6-luna"  # classification, extraction, search parsing
    llm_model_main: str = "gpt-6.2-sol"  # diary drafts, RAG answers
    llm_timeout_seconds: float = Field(default=30, gt=0)
    llm_max_output_tokens: int = Field(default=1024, ge=16)
    llm_transient_retries: int = Field(default=2, ge=0, le=5)
    llm_schema_retries: int = Field(default=2, ge=0, le=5)
    llm_circuit_failure_threshold: int = Field(default=5, ge=1)
    llm_circuit_cooldown_seconds: float = Field(default=60, gt=0)
    # Hard stop for paid calls per calendar month (Asia/Seoul). 0 = no AI calls at all.
    ai_monthly_token_budget: int = Field(default=2_000_000, ge=0)
    # Optional USD per 1M tokens, JSON: {"gpt-6-luna": {"input": 0.1, "output": 0.4}}
    ai_prices: dict[str, dict[str, float]] = {}

    # Speech-to-text (step 14): same OpenAI key; no audio files are persisted.
    stt_provider: Literal["auto", "openai", "fake"] = "auto"
    stt_model: str = "gpt-transcribe"
    stt_timeout_seconds: float = Field(default=60, gt=0)

    # RAG (step 10, DECISIONS.md S10-*). The embedding size is fixed by the DB column (1536).
    embedding_model: str = "text-embedding-3-small"
    rag_top_k: int = Field(default=3, ge=1, le=10)
    rag_min_score: float = Field(default=0.35, ge=0, le=1)  # cosine similarity floor
    knowledge_data_dir: str = "knowledge_sample"  # folder read by `python -m app.knowledge.ingest`

    # Demo data (python -m app.scripts.seed). No password = demo user is not created.
    demo_user_email: str = "demo@example.com"  # .local is rejected by email validation
    demo_user_password: SecretStr | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        # Accept "http://a,http://b" from .env.
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator(
        "demo_user_password",
        "openai_api_key",
        "openai_base_url",
        "smtp_username",
        "smtp_password",
        mode="before",
    )
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @property
    def effective_llm_provider(self) -> Literal["openai", "fake"]:
        if self.llm_provider == "auto":
            return "openai" if self.openai_api_key else "fake"
        return self.llm_provider

    @model_validator(mode="after")
    def _require_real_secret_in_prod(self) -> "Settings":
        if self.smtp_ssl and self.smtp_starttls:
            raise ValueError("SMTP_SSL and SMTP_STARTTLS cannot both be enabled")
        if bool(self.smtp_username) != bool(self.smtp_password):
            raise ValueError("SMTP username and password must be supplied together")
        if self.smtp_username and not (self.smtp_ssl or self.smtp_starttls):
            raise ValueError("Authenticated SMTP requires TLS")
        if self.app_env == Environment.PROD:
            secret = self.jwt_secret.get_secret_value()
            if secret == _DEV_JWT_SECRET or len(secret) < 32:
                raise ValueError("JWT_SECRET must be set to a random value of 32+ chars in prod")
        return self

    @property
    def is_prod(self) -> bool:
        return self.app_env == Environment.PROD

    @property
    def database_name(self) -> str:
        if self.app_env == Environment.TEST:
            return self.postgres_test_db or f"{self.postgres_db}_test"
        return self.postgres_db

    def database_url(self, database: str | None = None) -> URL:
        """SQLAlchemy URL. Special characters in the password are escaped by URL.create."""
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=database or self.database_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

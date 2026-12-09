from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    environment: Literal["development", "production", "test"] = "development"
    database_url: str = "sqlite:///./finshield.db"
    redis_url: str | None = None
    neo4j_uri: str | None = None
    neo4j_user: str = "neo4j"
    neo4j_password: str | None = None
    public_origin: str = "http://localhost:3000"
    secure_cookies: bool = False
    demo_mode: bool = False
    demo_admin_email: str = "analyst@example.invalid"
    demo_admin_password_hash: SecretStr | None = None
    model_path: str | None = None
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    otel_exporter_otlp_endpoint: str | None = None
    metrics_enabled: bool = False

    @model_validator(mode="after")
    def validate_deployment(self):
        origin = urlsplit(self.public_origin)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or (origin.path or origin.query or origin.fragment or origin.username)
        ):
            raise ValueError("PUBLIC_ORIGIN must be an exact HTTP(S) origin")
        if self.environment == "production" and (
            not self.secure_cookies
            or origin.scheme != "https"
            or not self.database_url.startswith("postgresql+psycopg://")
            or not self.redis_url
            or not self.neo4j_uri
            or not self.neo4j_password
            or self.demo_mode
        ):
            raise ValueError("Production requires HTTPS, secure cookies and all datastores")
        if self.neo4j_uri and not self.neo4j_password:
            raise ValueError("NEO4J_PASSWORD is required with NEO4J_URI")
        if bool(self.llm_base_url) != bool(self.llm_model):
            raise ValueError("LLM_BASE_URL and LLM_MODEL must be configured together")
        if self.llm_base_url:
            provider = urlsplit(self.llm_base_url)
            if (
                not provider.hostname
                or provider.username
                or provider.query
                or provider.fragment
                or (
                    provider.scheme != "https"
                    and not (
                        self.environment != "production"
                        and provider.scheme == "http"
                        and provider.hostname in {"localhost", "127.0.0.1", "::1"}
                    )
                )
            ):
                raise ValueError("LLM provider must use HTTPS outside local development")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()

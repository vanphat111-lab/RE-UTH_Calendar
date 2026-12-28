from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    database_url: SecretStr
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    jobs_enabled: bool = True
    weather_api_key: SecretStr | None = None
    payos_client_id: SecretStr | None = None
    payos_api_key: SecretStr | None = None
    payos_checksum_key: SecretStr | None = None
    caldera_api_url: str = ""
    caldera_api_key: SecretStr | None = None
    caldera_redirect_uri: str = ""
    encryption_key: SecretStr | None = None
    uth_concurrency: int = Field(default=3, ge=1, le=32)
    uth_cache_size: int = Field(default=1024, ge=1)
    ready_timeout: float = 2.0
    client_tokens: dict[str, SecretStr] = Field(default_factory=dict)
    admin_ids: dict[str, set[str]] = Field(default_factory=dict, repr=False)

    @field_validator("client_tokens")
    @classmethod
    def unique_tokens(cls, values: dict[str, SecretStr]) -> dict[str, SecretStr]:
        tokens = {secret.get_secret_value() for secret in values.values()}
        if (
            len(tokens) != len(values)
            or any(not key.strip() for key in values)
            or any(not t or len(t.split()) != 1 or t != t.strip() for t in tokens)
        ):
            raise ValueError("Expected distinct, nonempty client tokens and IDs")
        return values

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = Field(default="writer-mvp", validation_alias="APP_NAME")
    app_env: str = Field(default="development", validation_alias="APP_ENV")
    database_url: str = Field(
        default="sqlite:///./writer.db",
        validation_alias="DATABASE_URL",
    )
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    request_id_header: str = Field(default="X-Request-ID", validation_alias="REQUEST_ID_HEADER")
    db_echo: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()

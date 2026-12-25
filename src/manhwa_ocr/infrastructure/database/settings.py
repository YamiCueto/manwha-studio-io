from __future__ import annotations

from pathlib import Path
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_TEST_DB_NAME = "manhwa_studio_test"


class StorageSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    storage_root: Path = Field(default=Path("workspace"), alias="STORAGE_ROOT")

    def resolved_root(self) -> Path:
        return self.storage_root.expanduser().resolve()


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    host: str = Field(default="127.0.0.1", alias="DB_HOST")
    port: int = Field(default=3306, ge=1, le=65535, alias="DB_PORT")
    name: str = Field(default="manhwa_studio", alias="DB_NAME")
    user: str = Field(default="manhwa_app", alias="DB_USER")
    password: SecretStr = Field(default=SecretStr(""), alias="DB_PASSWORD")
    pool_size: int = Field(default=5, ge=1, le=50, alias="DB_POOL_SIZE")
    max_overflow: int = Field(default=5, ge=0, le=50, alias="DB_MAX_OVERFLOW")
    connect_timeout_seconds: int = Field(
        default=10, ge=1, le=120, alias="DB_CONNECT_TIMEOUT_SECONDS"
    )

    def build_sqlalchemy_url(self) -> str:
        safe_user = quote_plus(self.user)
        safe_password = quote_plus(self.password.get_secret_value())
        return (
            f"mysql+pymysql://{safe_user}:{safe_password}"
            f"@{self.host}:{self.port}/{self.name}?charset=utf8mb4"
        )

    def redacted_summary(self) -> str:
        return f"mysql+pymysql://{self.user}:***@{self.host}:{self.port}/{self.name}"


class MigrationDatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    host: str = Field(default="127.0.0.1", alias="DB_HOST")
    port: int = Field(default=3306, ge=1, le=65535, alias="DB_PORT")
    name: str = Field(default="manhwa_studio", alias="DB_NAME")
    user: str = Field(default="manhwa_migrator", alias="DB_MIGRATION_USER")
    password: SecretStr = Field(default=SecretStr(""), alias="DB_MIGRATION_PASSWORD")
    connect_timeout_seconds: int = Field(
        default=10, ge=1, le=120, alias="DB_CONNECT_TIMEOUT_SECONDS"
    )

    def build_sqlalchemy_url(self) -> str:
        safe_user = quote_plus(self.user)
        safe_password = quote_plus(self.password.get_secret_value())
        return (
            f"mysql+pymysql://{safe_user}:{safe_password}"
            f"@{self.host}:{self.port}/{self.name}?charset=utf8mb4"
        )


class TestDatabaseSettings(BaseSettings):
    __test__ = False

    model_config = SettingsConfigDict(
        env_file=".env.test",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    host: str = Field(default="127.0.0.1", alias="TEST_DB_HOST")
    port: int = Field(default=3306, ge=1, le=65535, alias="TEST_DB_PORT")
    name: str = Field(default=ALLOWED_TEST_DB_NAME, alias="TEST_DB_NAME")
    user: str = Field(default="manhwa_test_app", alias="TEST_DB_USER")
    password: SecretStr = Field(default=SecretStr(""), alias="TEST_DB_PASSWORD")
    migration_user: str = Field(default="manhwa_test_migrator", alias="TEST_DB_MIGRATION_USER")
    migration_password: SecretStr = Field(default=SecretStr(""), alias="TEST_DB_MIGRATION_PASSWORD")
    connect_timeout_seconds: int = Field(default=10, ge=1, le=120)

    @field_validator("name")
    @classmethod
    def enforce_isolated_test_schema(cls, value: str) -> str:
        if value != ALLOWED_TEST_DB_NAME:
            raise ValueError(
                f"Test suite refuses database '{value}'. Only '{ALLOWED_TEST_DB_NAME}' is allowed."
            )
        return value

    def build_app_url(self) -> str:
        safe_user = quote_plus(self.user)
        safe_password = quote_plus(self.password.get_secret_value())
        return (
            f"mysql+pymysql://{safe_user}:{safe_password}"
            f"@{self.host}:{self.port}/{self.name}?charset=utf8mb4"
        )

    def build_migration_url(self) -> str:
        safe_user = quote_plus(self.migration_user)
        safe_password = quote_plus(self.migration_password.get_secret_value())
        return (
            f"mysql+pymysql://{safe_user}:{safe_password}"
            f"@{self.host}:{self.port}/{self.name}?charset=utf8mb4"
        )

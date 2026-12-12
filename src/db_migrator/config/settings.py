from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    migration_config: Path = Path("configs/migration.json")
    log_dir: Path = Path("logs")
    log_level: str = "INFO"
    report_dir: Path = Path("reports")


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    url: SecretStr | None = None
    driver: str | None = None
    host: str | None = None
    port: int | None = None
    database: str | None = None
    username: str | None = None
    password: SecretStr | None = None

    def build_url(self):
        if self.url:
            return make_url(self.url.get_secret_value())
        if not self.driver or not self.database:
            raise ValueError(f"请配置 {self.model_config['env_prefix']}URL 或 DRIVER 和 DATABASE")
        return URL.create(
            self.driver,
            self.username,
            self.password.get_secret_value() if self.password else None,
            self.host,
            self.port,
            self.database,
        )


class SourceDatabaseSettings(DatabaseSettings):
    model_config = SettingsConfigDict(env_prefix="SOURCE_DB_")


class TargetDatabaseSettings(DatabaseSettings):
    model_config = SettingsConfigDict(env_prefix="TARGET_DB_")

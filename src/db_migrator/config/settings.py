from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL
from sqlalchemy.engine import make_url

# SQLAlchemy's implicit drivers can differ from the ones shipped with the project.
DEFAULT_DRIVERS = {"mysql": "mysql+pymysql", "postgresql": "postgresql+psycopg"}


def driver_name(name: str) -> str:
    return DEFAULT_DRIVERS.get(name.lower(), name)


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
            url = make_url(self.url.get_secret_value())
            return url.set(drivername=driver_name(url.drivername))
        if not self.driver or not self.database:
            raise ValueError(f"请配置 {self.model_config['env_prefix']}URL 或 DRIVER 和 DATABASE")
        return URL.create(
            driver_name(self.driver),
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

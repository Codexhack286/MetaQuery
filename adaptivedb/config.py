"""
AdaptiveDB — Central Configuration
All settings are loaded from environment variables or .env file.
"""
from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import AliasChoices, Field, PrivateAttr
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpportunityGateMode(str, Enum):
    """Which mode the opportunity gate operates in."""
    RULE_BASED = "rule_based"
    ML = "ml"


class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class PostgresSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="POSTGRES_", env_file=".env", extra="ignore")

    host: str = "localhost"
    port: int = 5432
    db: str = "adaptivedb"
    user: str = "adaptivedb"
    password: str = "adaptivedb_secret"

    @property
    def dsn(self) -> str:
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.db}"


class ShadowPostgresSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHADOW_POSTGRES_", env_file=".env", extra="ignore")

    host: str = "localhost"
    port: int = 5433
    db: str = "adaptivedb_shadow"
    user: str = "adaptivedb"
    password: str = "adaptivedb_secret"

    @property
    def dsn(self) -> str:
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.db}"


class ControllerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONTROLLER_", env_file=".env", extra="ignore")

    # How often the warm adaptation loop polls (seconds)
    warm_interval_sec: float = Field(default=10.0)
    # How often the deep optimization loop runs (seconds)
    deep_interval_sec: float = Field(default=60.0)
    candidate_portfolio_size: int = Field(default=8)
    max_validation_candidates: int = Field(default=3)
    validation_repetitions: int = Field(default=3)
    expected_repetitions: int = Field(default=20)
    rollback_consecutive_observations: int = Field(default=3, ge=1)
    policy_ttl_sec: float = Field(default=600.0, gt=0)


class OpportunityGateSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATE_", env_file=".env", extra="ignore")

    mode: OpportunityGateMode = Field(
        default=OpportunityGateMode.RULE_BASED,
        validation_alias=AliasChoices("OPPORTUNITY_GATE_MODE", "GATE_MODE"),
    )
    # Rule-based thresholds
    frequency_threshold: float = Field(
        default=5.0,
        validation_alias=AliasChoices("GATE_FREQUENCY_THRESHOLD", "frequency_threshold"),
    )
    latency_threshold_ms: float = Field(
        default=500.0,
        validation_alias=AliasChoices("GATE_LATENCY_THRESHOLD_MS", "latency_threshold_ms"),
    )
    min_net_benefit_ratio: float = Field(
        default=0.05,
        validation_alias=AliasChoices("MIN_NET_BENEFIT_RATIO", "GATE_MIN_NET_BENEFIT_RATIO"),
    )


class ShadowSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHADOW_", env_file=".env", extra="ignore")

    timeout_sec: float = 30.0


class Settings(BaseSettings):
    """Root settings object — use `get_settings()` to access."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    _settings_env_file: Path | None = PrivateAttr(default=None)

    log_level: LogLevel = LogLevel.INFO
    log_file: Path = Path("./logs/adaptivedb.log")
    knowledge_base_path: Path = Path("./data/knowledge_base.db")
    prometheus_url: str = "http://localhost:9090"
    mlflow_tracking_uri: str = "./mlruns"

    # Sub-settings are constructed manually to avoid prefix conflicts
    @property
    def postgres(self) -> PostgresSettings:
        return PostgresSettings(_env_file=self._settings_env_file or ".env")

    @property
    def shadow_postgres(self) -> ShadowPostgresSettings:
        return ShadowPostgresSettings(_env_file=self._settings_env_file or ".env")

    @property
    def controller(self) -> ControllerSettings:
        return ControllerSettings(_env_file=self._settings_env_file or ".env")

    @property
    def gate(self) -> OpportunityGateSettings:
        return OpportunityGateSettings(_env_file=self._settings_env_file or ".env")

    @property
    def shadow(self) -> ShadowSettings:
        return ShadowSettings(_env_file=self._settings_env_file or ".env")


_settings: Settings | None = None


def get_settings(config_file: Path | None = None) -> Settings:
    """Return the singleton Settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings(_env_file=config_file or ".env")
        _settings._settings_env_file = config_file
    return _settings

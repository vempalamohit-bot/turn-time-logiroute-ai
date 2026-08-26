from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Logistics Operations Control Tower API"
    database_url: str = "postgresql+psycopg://loct_app:loct_local_password@localhost:5544/loct_unified_ops"
    cors_origins: str = "http://localhost:5185"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    @property
    def origins(self) -> list[str]:
        return [value.strip() for value in self.cors_origins.split(",") if value.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()

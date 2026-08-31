from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Logistics Operations Control Tower API"
    database_url: str = "postgresql+psycopg://loct_app:loct_local_password@localhost:5544/loct_unified_ops"
    cors_origins: str = "http://localhost:5185"
    route_update_interval_minutes: int = 5
    route_cost_fuel_per_mile_usd: float = 1.35
    route_cost_toll_per_mile_usd: float = 0.12
    route_cost_driver_per_hour_usd: float = 38.0
    route_cost_maintenance_per_mile_usd: float = 0.18
    route_cost_detention_per_hour_usd: float = 65.0
    route_cost_load_factor_per_mile_usd: float = 0.05
    route_cost_per_pallet_handling_usd: float = 3.5
    route_cost_material_impact_usd: float = 250.0
    route_approval_material_variance_pct: float = 12.5
    route_approval_cooldown_minutes: int = 20
    route_deviation_min_progress_regression_miles: float = 4.0
    route_deviation_noise_tolerance_miles: float = 0.8
    route_deviation_min_consecutive_increases: int = 2
    route_legitimate_traffic_delay_minutes: int = 18
    route_legitimate_weather_delay_minutes: int = 10
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    @property
    def origins(self) -> list[str]:
        return [value.strip() for value in self.cors_origins.split(",") if value.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./munim_dev.db"
    jwt_secret: str = "dev-only-change-me"
    jwt_access_minutes: int = 30
    jwt_refresh_days: int = 7
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    create_tables: bool = True  # dev convenience; Alembic owns schema in prod
    environment: str = "dev"

    llm_provider: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    ocr_engine: str = "tesseract"
    tesseract_cmd: str = ""
    tessdata_dir: str = ""

    price_tolerance_pct: float = 2.0
    qty_tolerance: int = 0
    bank_recent_change_days: int = 30
    weekly_budget_override: bool = False
    max_upload_mb: int = 10

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

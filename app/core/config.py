from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Transaction Processing Pipeline"
    DEBUG: bool = False

    DATABASE_URL: str = "postgresql://postgres:postgres@postgres:5432/transactions"
    REDIS_URL: str = "redis://redis:6379/0"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-flash"
    GEMINI_BATCH_SIZE: int = 25
    GEMINI_MAX_RETRIES: int = 3
    GEMINI_RETRY_BASE_DELAY: float = 2.0

    UPLOAD_DIR: str = "/app/uploads"
    MAX_UPLOAD_SIZE_MB: int = 50

    ALLOWED_CATEGORIES: list[str] = [
        "Food",
        "Shopping",
        "Travel",
        "Transport",
        "Utilities",
        "Cash Withdrawal",
        "Entertainment",
        "Other",
    ]

    DOMESTIC_MERCHANTS_USD: list[str] = ["Swiggy", "Ola", "IRCTC"]


@lru_cache
def get_settings() -> Settings:
    return Settings()

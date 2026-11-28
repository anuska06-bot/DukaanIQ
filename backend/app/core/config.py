from functools import lru_cache
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_NAME: str = "DukaanIQ API"
    DATABASE_URL: str = "sqlite:///./dukaaniq.db"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    QWEN_API_KEY: str = ""
    QWEN_BASE_URL: str = "https://api-inference.modelscope.ai/v1"
    QWEN_MODEL: str = "Qwen-Ambassador/Qwen4-Max"

    OTP_PROVIDER: str = "demo"
    DEMO_OTP: str = "123456"
    OTP_EXPIRY_SECONDS: int = 300
    OTP_MAX_ATTEMPTS: int = 3
    OTP_LOCK_SECONDS: int = 600
    OTP_RESEND_COOLDOWN_SECONDS: int = 30

    SESSION_TTL_DAYS: int = 7
    UNDO_WINDOW_SECONDS: int = 10
    MAX_ENTRY_PAISE: int = 50_000_000  # Rs 5,00,000

    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:5500,http://localhost:8000"
    UPLOAD_DIR: str = "./storage/uploads"
    MAX_UPLOAD_MB: int = 5
    LOG_LEVEL: str = "INFO"
    SEED_DEMO: bool = False

    @property
    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def gemini_configured(self) -> bool:
        key = (self.GEMINI_API_KEY or "").strip()
        return bool(key) and key != "your-gemini-api-key-here"

    @property
    def qwen_configured(self) -> bool:
        key = (self.QWEN_API_KEY or "").strip()
        return bool(key) and key != "your-qwen-api-key-here"

    @field_validator("APP_ENV")
    @classmethod
    def validate_env(cls, v: str) -> str:
        return v.lower().strip()

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        url = (v or "").strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://"):]
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return "postgresql+psycopg://" + url[len("postgresql://"):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()

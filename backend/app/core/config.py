from pydantic import model_validator
from pydantic_settings import BaseSettings
from typing import List
import os

DEFAULT_DEV_JWT_SECRET = "moil-sih-2026-super-secret-key-change-in-prod"


class Settings(BaseSettings):
    PROJECT_NAME: str = "Dongri Buzurg AI Backend"
    ENV: str = "production"

    # comma separated string -> list
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:5175,http://127.0.0.1:5175,http://localhost:3000,http://127.0.0.1:3000"

    JWT_SECRET: str = DEFAULT_DEV_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 8

    DATA_DIR: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../data/processed"))
    MODEL_DIR: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../data/processed"))
    FRONTEND_DIST_DIR: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../frontend/dist"))
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Logging level — WARNING by default to eliminate per-request stdout overhead
    LOG_LEVEL: str = "WARNING"

    # Weather feature — default OFF for demo-day network reliability
    WEATHER_ENABLED: bool = False
    OPENWEATHER_API_KEY: str = ""

    # Google Gemini API Key & active model list for Geological Copilot (comma-separated)
    GEMINI_API_KEY: str = ""
    GEMINI_MODELS: str = "gemini-3.8-flash,gemini-3-flash-preview,gemini-2.5-flash-lite"

    @property
    def cors_origins(self) -> List[str]:
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def gemini_models_list(self) -> List[str]:
        return [m.strip() for m in self.GEMINI_MODELS.split(",") if m.strip()]

    @model_validator(mode="after")
    def validate_runtime_security(self) -> "Settings":
        env_name = (self.ENV or "").strip().lower()
        if env_name != "local":
            if not self.JWT_SECRET or self.JWT_SECRET == DEFAULT_DEV_JWT_SECRET:
                raise ValueError(
                    "Default or empty JWT_SECRET is forbidden outside ENV=local. Set a strong JWT_SECRET."
                )
        return self

    class Config:
        env_file = (
            os.path.abspath(os.path.join(os.path.dirname(__file__), "../../.env")),
            ".env",
        )
        env_file_encoding = 'utf-8'
        extra = 'ignore'


settings = Settings()

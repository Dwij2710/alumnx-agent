"""Settings come from environment variables. Locally they are read from the .env file in the project root."""
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, SecretStr

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


class Settings(BaseModel):
    # SecretStr keeps these values out of logs and error messages.
    database_url: SecretStr
    gemini_api_key: SecretStr
    alumnx_mcp_url: SecretStr
    dashboard_password: SecretStr
    session_secret: SecretStr


@lru_cache
def get_settings() -> Settings:
    return Settings(**{name: os.getenv(name.upper(), "").strip() for name in Settings.model_fields})

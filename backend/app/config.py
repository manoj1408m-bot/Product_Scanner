import os
from pathlib import Path
from typing import List, Optional, Tuple
from dotenv import dotenv_values
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DOTENV_FILE = BACKEND_ROOT / ".env"

_API_KEYS_TO_PROTECT = (
    "SEARCH_PROVIDER",
    "SERPER_API_KEY",
    "TAVILY_API_KEY",
    "BRAVE_SEARCH_API_KEY",
    "SERPAPI_API_KEY",
    "GS1_API_BASE_URL",
    "GS1_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
)


class Settings(BaseSettings):
    APP_NAME: str = "NIYAM 360"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str = "niyam360-dev-secret-key-change-in-production-360"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    DATABASE_URL: str = "sqlite:///./niyam360.db"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    UPLOAD_DIR: str = "./storage/uploads"
    REPORT_DIR: str = "./storage/reports"
    MAX_UPLOAD_SIZE_MB: int = 10

    OPEN_FOOD_FACTS_ENABLED: bool = True
    OPEN_BEAUTY_FACTS_ENABLED: bool = True
    OPEN_PRODUCTS_FACTS_ENABLED: bool = True
    GS1_API_BASE_URL: str = ""
    GS1_API_KEY: str = ""
    HTTP_TIMEOUT_SECONDS: float = 8.0

    # Live Internet Search Providers (backend-only, never exposed to frontend)
    SEARCH_PROVIDER: str = "auto"  # auto | serper | tavily | brave | serpapi
    SERPER_API_KEY: str = ""
    TAVILY_API_KEY: str = ""
    BRAVE_SEARCH_API_KEY: str = ""
    SERPAPI_API_KEY: str = ""
    WEB_SEARCH_TIMEOUT_SECONDS: float = 10.0
    WEB_FETCH_TIMEOUT_SECONDS: float = 8.0
    WEB_SEARCH_MAX_FETCH_URLS: int = 6

    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    model_config = SettingsConfigDict(
        env_file=str(DOTENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        p = Path(self.UPLOAD_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def report_path(self) -> Path:
        p = Path(self.REPORT_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p


_CACHED_SETTINGS: Optional[Tuple[Optional[float], Settings]] = None


def _strip_empty_protected_env_vars() -> None:
    """Prevent empty shell environment variables (e.g. SERPER_API_KEY='') from masking backend/.env."""
    for key in _API_KEYS_TO_PROTECT:
        if key in os.environ and not os.environ[key].strip():
            os.environ.pop(key, None)


def get_settings(force_reload: bool = False) -> Settings:
    """
    Load Pydantic Settings using absolute backend/.env path, automatically reloading whenever
    backend/.env is modified on disk and preventing blank env vars from overriding .env keys.
    """
    global _CACHED_SETTINGS
    dotenv_mtime = DOTENV_FILE.stat().st_mtime if DOTENV_FILE.exists() else None
    if not force_reload and _CACHED_SETTINGS is not None and _CACHED_SETTINGS[0] == dotenv_mtime:
        return _CACHED_SETTINGS[1]

    _strip_empty_protected_env_vars()
    s = Settings()

    # Fallback overlay directly from backend/.env if any protected field is still blank
    if DOTENV_FILE.exists():
        file_vals = dotenv_values(DOTENV_FILE)
        for key in _API_KEYS_TO_PROTECT:
            cur = getattr(s, key, "")
            fval = (file_vals.get(key) or "").strip()
            if (not isinstance(cur, str) or not cur.strip()) and fval:
                setattr(s, key, fval)

    _CACHED_SETTINGS = (dotenv_mtime, s)
    return s

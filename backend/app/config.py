from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FRONTEND_DIR = BACKEND_DIR.parent / "frontend"


class Settings(BaseSettings):
    """Configuration comes from GA_* environment variables or backend/.env.

    Secrets (database password etc.) live only in the environment, never in code.
    """

    model_config = SettingsConfigDict(env_file=".env", env_prefix="GA_", extra="ignore")

    environment: str = "development"
    database_url: str = "sqlite:///./global_awareness_dev.db"
    cors_origins: list[str] = []
    serve_frontend: bool = True
    frontend_dir: Path = DEFAULT_FRONTEND_DIR
    reports_per_hour_per_client: int = 5
    reports_per_hour_overall: int = 200

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

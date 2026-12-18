from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RHP_", env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql://rhp:rhp@localhost:5435/rhp"
    data_dir: Path = ROOT / "data"
    web_dir: Path = ROOT / "web" / "dist"

    # Claude model for answers and reports; the eval judge uses judge_model (defaults to the same)
    model: str = "claude-opus-5-5"
    # one effort level for every call (low/medium/high); unset keeps each call's own level
    effort: str | None = None
    judge_model: str | None = None
    embed_model: str = "BAAI/bge-small-en-v1.5"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # retrieval defaults (the eval compares these)
    candidates: int = 40  # per retriever, before fusion
    top_k: int = 8  # passages given to the model

    # public demo guard rails
    ask_per_ip_per_hour: int = 20
    ask_daily_budget_usd: float = 5.0

    # llm-lens tracing (optional)
    lens_endpoint: str | None = None
    lens_api_key: str | None = None
    environment: str = "dev"


@lru_cache
def settings() -> Settings:
    return Settings()

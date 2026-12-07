from pydantic_settings import BaseSettings
from pathlib import Path

class Settings(BaseSettings):
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_TEMPERATURE: float = 0
    DATA_DIR: str = "./data/uploads"
    DB_PATH: str = ""          # demo sqlite
    REPORT_DB_PATH: str = ""
    MAX_UPLOAD_MB: int = 50
    MAX_SQL_ROWS: int = 1000
    SQL_TIMEOUT_MS: int = 5000
    MAX_RETRIES: int = 3

    model_config = {"env_file": ".env", "extra": "ignore"}

    def resolve_path(self, path: str) -> str:
        p = Path(path)
        if not p.is_absolute():
            p = Path.cwd() / p
        # create parent dirs
        if p.suffix:
            p.parent.mkdir(parents=True, exist_ok=True)
        else:
            p.mkdir(parents=True, exist_ok=True)
        return str(p.resolve())

settings = Settings()

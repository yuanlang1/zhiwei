from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")
    data_dir: Path = BACKEND_ROOT / "data"
    chroma_host: str = "127.0.0.1"
    chroma_port: int = 8000
    chroma_index_version: str = "qwen3-7-embedding-flash-v1"
    cookie_secure: bool = False
    embedding_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_api_key: str = ""
    embedding_model: str = "qwen3.7-text-embedding-flash"
    embedding_timeout: int = Field(default=60, ge=1)
    embedding_batch_size: int = Field(default=16, ge=1, le=20)
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: int = Field(default=60, ge=1)
    max_upload_files: int = Field(default=20, ge=1, le=20)
    max_upload_mb: int = Field(default=50, ge=1, le=50)
    chunk_size: int = Field(default=900, ge=100)
    chunk_overlap: int = Field(default=150, ge=0)
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    @model_validator(mode="after")
    def validate_paths_and_overlap(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if not self.data_dir.is_absolute():
            self.data_dir = BACKEND_ROOT / self.data_dir
        self.data_dir = self.data_dir.resolve()
        return self

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"


@lru_cache
def get_settings() -> Settings:
    return Settings()

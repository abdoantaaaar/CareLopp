from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    careloop_environment: str = "development"
    database_url: str = "sqlite:///./careloop.db"
    direct_database_url: str | None = None
    jwt_secret_key: str = "local-development-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    allowed_origins: list[str] = ["http://localhost:8081"]
    allowed_origin_regex: str | None = None
    upload_dir: str = "./uploads"
    max_upload_bytes: int = 10 * 1024 * 1024
    activation_token_expire_minutes: int = 60
    activation_deep_link_base: str = "careloopai://auth/activate"
    password_reset_email_enabled: bool = False
    groq_api_key: str | None = None
    groq_stt_model: str = "whisper-large-v3"
    groq_timeout_seconds: float = 60.0
    stt_max_upload_bytes: int = 20 * 1024 * 1024
    openrouter_api_key: str | None = None
    openrouter_model: str = "nvidia/nemotron-3.5-lightning:free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_http_referer: str = "http://localhost:8081"
    openrouter_timeout_seconds: float = 90.0
    medical_summarization_enabled: bool = False
    medical_summarization_max_tokens: int = 3000
    medical_summarization_temperature: float = 0.2
    medical_summarization_max_transcript_chars: int = 30_000
    openrouter_embedding_model: str = "nvidia/nemotron-3.5-embed-1b:free"
    openrouter_embeddings_url: str = "https://openrouter.ai/api/v1/embeddings"
    embedding_dimensions: int = 2048
    embedding_timeout_seconds: float = 60.0
    rag_enabled: bool = False
    rag_allow_authorized_development_data: bool = False
    rag_max_document_chars: int = 30_000
    rag_worker_max_attempts: int = 4
    rag_answer_enabled: bool = False
    rag_answer_provider: str = "groq"
    rag_answer_model: str = "openai/gpt-oss-120b"
    rag_answer_timeout_seconds: float = 45.0
    rag_answer_max_retries: int = 2
    rag_answer_max_tokens: int = 900
    rag_answer_temperature: float = 0.0
    doctor_agent_reasoning_effort: Literal["low", "medium", "high"] = "low"
    doctor_agent_deadline_seconds: float = 25.0
    doctor_agent_enabled: bool = True
    doctor_agent_max_tool_iterations: int = 6
    patient_story_max_tokens: int = 3000
    patient_story_reasoning_effort: Literal["low", "medium", "high"] = "low"
    patient_story_timeout_seconds: float = 12.0
    patient_story_provider_max_retries: int = 0
    patient_story_provider_fallback_enabled: bool = True
    patient_story_dynamic_followup_enabled: bool = False
    rag_answer_top_k: int = 4
    rag_answer_min_similarity: float = 0.2
    rag_answer_max_evidence_chars: int = 14_000
    elevenlabs_api_key: str | None = None
    elevenlabs_voice_id: str | None = None
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    elevenlabs_base_url: str = "https://api.elevenlabs.io/v1"
    elevenlabs_output_format: str = "mp3_44100_128"
    elevenlabs_timeout_seconds: float = 30.0
    elevenlabs_max_text_chars: int = 1000
    voice_ticket_expire_seconds: int = 90
    voice_websocket_max_chunks: int = 256
    patient_followup_intervals_days: list[int] = [2, 7, 14]
    synthetic_staging_database: bool = False
    development_followup_test_mode: bool = False
    development_followup_test_patient_id: str | None = None
    development_followup_test_all_accounts: bool = False
    auto_create_tables: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("patient_followup_intervals_days", mode="before")
    @classmethod
    def parse_followup_intervals(cls, value: str | list[int]) -> list[int]:
        raw = [int(item.strip()) for item in value.split(",") if item.strip()] if isinstance(value, str) else value
        cleaned = sorted({item for item in raw if 1 <= item <= 365})
        if not cleaned:
            raise ValueError("PATIENT_FOLLOWUP_INTERVALS_DAYS must contain at least one day from 1 to 365")
        return cleaned

    @property
    def normalized_database_url(self) -> str:
        url = self.database_url
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        return url

    @property
    def normalized_direct_database_url(self) -> str:
        url = self.direct_database_url or self.database_url
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        return url

    def ensure_upload_dir(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()

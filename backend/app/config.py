"""Конфигурация UniPulse с поддержкой .env и живого переключения режимов ИИ."""

from __future__ import annotations

import hmac
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
FRONTEND_DIST_DIR = PROJECT_ROOT / "frontend" / "dist"

load_dotenv(PROJECT_ROOT / ".env", override=False)

LLMProviderType = Literal[
    "cloud_api",
    "strata_local",
    "embedded_local",
    "extractive_fallback",
]


class LLMSettings(BaseModel):
    """Настройки подключения к ИИ, изменяемые на лету из веб-интерфейса."""

    profile: Literal["lite", "full"] = Field(
        default_factory=lambda: (
            "full" if os.getenv("UNIPULSE_PROFILE", "lite").lower() == "full" else "lite"
        )
    )
    provider: LLMProviderType = Field(
        default_factory=lambda: _parse_provider(os.getenv("LLM_PROVIDER", "strata_local"))
    )
    cloud_api_base_url: str = Field(
        default_factory=lambda: os.getenv(
            "CLOUD_API_BASE_URL", "https://api.claudehub.fun/v1"
        )
    )
    cloud_api_key: str = Field(
        default_factory=lambda: os.getenv("CLOUD_API_KEY", "")
    )
    cloud_api_model: str = Field(
        default_factory=lambda: os.getenv("CLOUD_API_MODEL", "claude-sonnet-5-5")
    )
    strata_api_base_url: str = Field(
        default_factory=lambda: os.getenv(
            "STRATA_API_BASE_URL", "http://127.0.0.1:47831/v1"
        )
    )
    strata_api_key: str = Field(
        default_factory=lambda: os.getenv("STRATA_API_KEY", "")
    )
    strata_api_model: str = Field(
        default_factory=lambda: os.getenv(
            "STRATA_API_MODEL", "qwen4-35b-a3b-gsq-rco-iq3_xxs"
        )
    )
    embedded_gguf_path: str = Field(
        default_factory=lambda: os.getenv("EMBEDDED_GGUF_PATH", "")
    )
    embedding_model: str = Field(
        default_factory=lambda: os.getenv(
            "EMBEDDING_MODEL", "sergeyzh/rubert-mini-frida"
        )
    )
    pii_ner_model: str = Field(
        default_factory=lambda: os.getenv(
            "PII_NER_MODEL", "r1char9/ner-rubert-tiny-RuNews"
        )
    )
    cluster_threshold: float = Field(default=0.46, ge=0.15, le=0.85)
    time_window_days: int = Field(default=7, ge=1, le=60)
    auto_fallback: bool = Field(default=True)

    def public_view(self) -> dict:
        """Безопасное представление настроек для UI (ключи маскируются)."""
        data = self.model_dump()
        data["cloud_api_key_set"] = bool(self.cloud_api_key.strip())
        data["strata_api_key_set"] = bool(self.strata_api_key.strip())
        data["cloud_api_key"] = _mask_secret(self.cloud_api_key)
        data["strata_api_key"] = _mask_secret(self.strata_api_key)
        return data


def _parse_provider(raw: str) -> LLMProviderType:
    allowed = {"cloud_api", "strata_local", "embedded_local", "extractive_fallback"}
    clean = (raw or "strata_local").strip().lower()
    return clean if clean in allowed else "strata_local"  # type: ignore[return-value]


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:6]}...{value[-4:]}"


class AppConfig(BaseModel):
    host: str = Field(default_factory=lambda: os.getenv("HOST", "0.0.0.0"))
    port: int = Field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    telegram_bot_token: str = Field(
        default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", "")
    )
    admin_bot_token: str = Field(
        default_factory=lambda: os.getenv("ADMIN_BOT_TOKEN", "")
    )
    admin_password: str = Field(
        default_factory=lambda: os.getenv("ADMIN_PASSWORD", "admin111")
    )
    admin2_password: str = Field(
        default_factory=lambda: os.getenv("ADMIN2_PASSWORD", "admin222")
    )
    public_app_url: str = Field(
        default_factory=lambda: os.getenv("PUBLIC_APP_URL", "http://localhost:8000")
    )
    llm: LLMSettings = Field(default_factory=LLMSettings)

    def resolve_admin_account(self, password: str) -> dict[str, str] | None:
        entered = (password or "").strip()
        if not entered:
            return None
        p1 = self.admin_password.strip()
        p2 = self.admin2_password.strip()
        if p1 and hmac.compare_digest(entered, p1):
            return {"admin_id": "111", "name": "111", "label": "Кабинет 111"}
        if p2 and hmac.compare_digest(entered, p2):
            return {"admin_id": "222", "name": "222", "label": "Кабинет 222"}
        return None


def load_config() -> AppConfig:
    return AppConfig()

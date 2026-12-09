"""Настройки агента из переменных окружения (или файла .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv необязателен
    pass


def _get(name: str, default: str | None = None, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Не задана переменная окружения {name} (см. .env.example)")
    return value or ""


@dataclass(frozen=True)
class Config:
    anthropic_api_key: str
    model: str
    max_tokens: int
    web_search_max_uses: int
    max_doc_chars: int
    max_files_per_run: int
    subject_prefix: str
    drive_folder_id: str
    report_email: str
    google_client_id: str
    google_client_secret: str
    google_refresh_token: str

    @classmethod
    def from_env(cls, need_google: bool = True) -> "Config":
        return cls(
            anthropic_api_key=_get("ANTHROPIC_API_KEY", required=True),
            model=_get("CLAUDE_MODEL", "claude-sonnet-5-5"),
            max_tokens=int(_get("CLAUDE_MAX_TOKENS", "32000")),
            web_search_max_uses=int(_get("WEB_SEARCH_MAX_USES", "15")),
            max_doc_chars=int(_get("MAX_DOC_CHARS", "300000")),
            max_files_per_run=int(_get("MAX_FILES_PER_RUN", "3")),
            subject_prefix=_get("SUBJECT_PREFIX", "Вопросы к автору: "),
            drive_folder_id=_get("DRIVE_FOLDER_ID", required=need_google),
            report_email=_get("REPORT_EMAIL", required=need_google),
            google_client_id=_get("GOOGLE_CLIENT_ID", required=need_google),
            google_client_secret=_get("GOOGLE_CLIENT_SECRET", required=need_google),
            google_refresh_token=_get("GOOGLE_REFRESH_TOKEN", required=need_google),
        )

"""Settings, read from the environment (and from .env when it is there)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _get(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _int(name: str, default: int) -> int:
    value = _get(name)
    return int(value) if value.isdigit() else default


@dataclass(frozen=True)
class Settings:
    database_url: str
    public_base_url: str
    # chat agent
    anthropic_api_key: str
    chat_model: str
    openai_api_key: str
    openai_model: str
    ai_replies_per_day: int
    # voice platform
    retell_api_key: str
    retell_public_key: str
    retell_model: str
    voice_languages: list[str]
    voice_calls_per_visitor_per_day: int
    voice_calls_per_address_per_day: int
    # who the demo is for: greeted by name in the chat and on the call
    client_name: str
    client_name_ar: str
    # footer
    greatodeal_whatsapp: str
    greatodeal_url: str


def settings() -> Settings:
    """Read fresh each time, so tests and the setup script see changes."""
    return Settings(
        database_url=_get("DATABASE_URL", f"sqlite:///{(ROOT / 'data' / 'demo.db').as_posix()}"),
        public_base_url=_get("PUBLIC_BASE_URL").rstrip("/"),
        anthropic_api_key=_get("ANTHROPIC_API_KEY"),
        chat_model=_get("CHAT_MODEL", "claude-haiku-5-5"),
        openai_api_key=_get("OPENAI_API_KEY"),
        openai_model=_get("OPENAI_MODEL", "gpt-4.1"),
        ai_replies_per_day=_int("AI_REPLIES_PER_DAY", 2000),
        retell_api_key=_get("RETELL_API_KEY"),
        retell_public_key=_get("RETELL_PUBLIC_KEY"),
        retell_model=_get("RETELL_MODEL", "gpt-4.1"),
        voice_languages=[x.strip() for x in _get("VOICE_LANGUAGES", "en-US").split(",") if x.strip()],
        voice_calls_per_visitor_per_day=_int("VOICE_CALLS_PER_VISITOR_PER_DAY", 1),
        voice_calls_per_address_per_day=_int("VOICE_CALLS_PER_ADDRESS_PER_DAY", 5),
        client_name=_get("CLIENT_NAME", "Mr Ritter"),
        client_name_ar=_get("CLIENT_NAME_AR", "السيد ريتر"),
        greatodeal_whatsapp="".join(ch for ch in _get("GREATODEAL_WHATSAPP", "923011060841") if ch.isdigit()),
        greatodeal_url=_get("GREATODEAL_URL", "https://greatodeal.tech"),
    )

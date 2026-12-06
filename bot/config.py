import os
from dataclasses import dataclass


def _str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _int(name: str, default: int) -> int:
    v = _str(name)
    return int(v) if v else default


@dataclass(frozen=True)
class Config:
    telegram_token: str
    owner_id: int | None
    user_name: str
    tz: str
    city: str
    country: str
    prayer_method: int
    fajr_offset_min: int
    fallback_time: str
    followup_hours: int
    followup_latest: str
    min_letters: int
    max_ayat: int
    translation: str
    ai_provider: str
    anthropic_key: str
    anthropic_model: str
    openai_key: str
    openai_model: str
    openai_base_url: str
    data_dir: str


def load() -> Config:
    owner = _str("OWNER_ID")
    return Config(
        telegram_token=_str("TELEGRAM_TOKEN"),
        owner_id=int(owner) if owner else None,
        user_name=_str("USER_NAME", "Rifi"),
        tz=_str("TZ", "Europe/Madrid"),
        city=_str("CITY", "Barcelona"),
        country=_str("COUNTRY", "Spain"),
        prayer_method=_int("PRAYER_METHOD", 3),
        fajr_offset_min=_int("FAJR_OFFSET_MIN", 15),
        fallback_time=_str("FALLBACK_TIME", "07:00"),
        followup_hours=_int("FOLLOWUP_HOURS", 5),
        followup_latest=_str("FOLLOWUP_LATEST", "22:00"),
        min_letters=_int("MIN_LETTERS", 300),
        max_ayat=_int("MAX_AYAT", 12),
        translation=_str("TRANSLATION", "es.garcia"),
        ai_provider=_str("AI_PROVIDER", "anthropic").lower(),
        anthropic_key=_str("ANTHROPIC_API_KEY"),
        anthropic_model=_str("ANTHROPIC_MODEL", "claude-haiku-5-5"),
        openai_key=_str("OPENAI_API_KEY"),
        openai_model=_str("OPENAI_MODEL", "gpt-4o-mini"),
        openai_base_url=_str("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        data_dir=_str("DATA_DIR", "/data"),
    )

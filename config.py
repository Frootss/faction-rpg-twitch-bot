"""Конфигурация бота. Все значения читаются из переменных окружения."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: str = ".env") -> None:
    """Минимальный загрузчик .env без внешних зависимостей."""
    env_file = Path(path)
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw is not None and raw.strip() else default


@dataclass(frozen=True)
class Config:
    token: str = field(default_factory=lambda: os.getenv("TWITCH_TOKEN", ""))
    nick: str = field(default_factory=lambda: os.getenv("TWITCH_NICK", ""))
    channel: str = field(default_factory=lambda: os.getenv("TWITCH_CHANNEL", ""))
    moderators: frozenset[str] = field(
        default_factory=lambda: frozenset(
            n.strip().lower()
            for n in os.getenv("MODERATORS", "").split(",")
            if n.strip()
        )
    )
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", "bot_state.db"))
    # {N} в приветствии = время до ОКНА ПРИКАЗОВ первой миссии, не до анонса.
    # Анонс (Этап 2) публикуется за 2 минуты до окна.
    first_mission_minutes: int = field(
        default_factory=lambda: _int("FIRST_MISSION_MINUTES", 10)
    )
    idle_first_minutes: int = field(default_factory=lambda: _int("IDLE_FIRST_MINUTES", 4))
    idle_next_minutes: int = field(default_factory=lambda: _int("IDLE_NEXT_MINUTES", 10))
    idle_max_count: int = field(default_factory=lambda: _int("IDLE_MAX_COUNT", 3))
    # Этап 2: цикл миссий (все тайминги в минутах, длительность окна — в секундах для команд).
    announce_before_minutes: int = field(
        default_factory=lambda: _int("ANNOUNCE_BEFORE_MINUTES", 2)
    )
    order_window_minutes: int = field(default_factory=lambda: _int("ORDER_WINDOW_MINUTES", 5))
    resolution_minutes: int = field(default_factory=lambda: _int("RESOLUTION_MINUTES", 20))
    result_minutes: int = field(default_factory=lambda: _int("RESULT_MINUTES", 5))
    intermission_minutes: int = field(default_factory=lambda: _int("INTERMISSION_MINUTES", 6))
    order_change_cooldown_sec: float = field(
        default_factory=lambda: float(os.getenv("ORDER_CHANGE_COOLDOWN_SEC", "30"))
    )
    loot_base: int = field(default_factory=lambda: _int("LOOT_BASE", 5))
    deterministic_seed: int = field(default_factory=lambda: _int("DETERMINISTIC_SEED", 1337))
    command_prefix: str = "!"

    # Этап 8: XP / титулы
    xp_stream_cap: int = field(default_factory=lambda: _int("XP_STREAM_CAP", 200))
    xp_message_cooldown_sec: float = field(default_factory=lambda: float(os.getenv("XP_MESSAGE_COOLDOWN_SEC", "90")))
    xp_hour_cap: int = field(default_factory=lambda: _int("XP_HOUR_CAP", 80))

    # Этап 8: игровые лимиты (редактируются в админ-панели)
    arsenal_limit: int = field(default_factory=lambda: _int("ARSENAL_LIMIT", 3))
    false_trail_percent: float = field(default_factory=lambda: float(os.getenv("FALSE_TRAIL_PERCENT", "12")))
    intel_reserve_cap: int = field(default_factory=lambda: _int("INTEL_RESERVE_CAP", 3))
    intel_reserve_bonus: float = field(default_factory=lambda: float(os.getenv("INTEL_RESERVE_BONUS", "15")))

    # Этап 8: антиспам / скоринг
    spam_limit_sec: float = field(default_factory=lambda: float(os.getenv("SPAM_LIMIT_SEC", "5")))
    duplicate_window_sec: float = field(default_factory=lambda: float(os.getenv("DUPLICATE_WINDOW_SEC", "10")))
    batch_interval_sec: float = field(default_factory=lambda: float(os.getenv("BATCH_INTERVAL_SEC", "30")))
    join_cooldown_sec: float = field(default_factory=lambda: float(os.getenv("JOIN_COOLDOWN_SEC", "10")))
    switch_cooldown_sec: float = field(default_factory=lambda: float(os.getenv("SWITCH_COOLDOWN_SEC", "60")))
    spam_score_threshold: int = field(default_factory=lambda: _int("SPAM_SCORE_THRESHOLD", 3))
    spam_preset: str = field(default_factory=lambda: os.getenv("SPAM_PRESET", "medium").strip().lower())

    # Этап 8: админ-панель
    admin_host: str = field(default_factory=lambda: os.getenv("ADMIN_HOST", "127.0.0.1"))
    admin_port: int = field(default_factory=lambda: _int("ADMIN_PORT", 8000))
    admin_token: str = field(default_factory=lambda: os.getenv("ADMIN_TOKEN", ""))
    admin_rate_limit_anon: int = field(default_factory=lambda: _int("ADMIN_RATE_LIMIT_ANON", 30))
    admin_rate_limit_auth: int = field(default_factory=lambda: _int("ADMIN_RATE_LIMIT_AUTH", 120))

    @property
    def irc_host(self) -> str:
        return os.getenv("IRC_HOST", "irc.chat.twitch.tv")

    @property
    def irc_port(self) -> int:
        return _int("IRC_PORT", 6697)

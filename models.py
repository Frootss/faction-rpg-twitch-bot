"""Доменные модели состояния мира (Этап 1: нулевые ресурсы)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from text_utils import plural_wins


class Faction(str, Enum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


FACTION_A_NAME = "Легион Порядка"
FACTION_B_NAME = "Культ Пепла"
FACTION_C_NAME = "Синдикат Химеры"
FACTION_D_NAME = "Секта Разлома"

FACTION_NAMES: dict[Faction, str] = {
    Faction.A: FACTION_A_NAME,
    Faction.B: FACTION_B_NAME,
    Faction.C: FACTION_C_NAME,
    Faction.D: FACTION_D_NAME,
}

FACTION_ALIASES: dict[str, Faction] = {
    "a": Faction.A,
    "легион": Faction.A,
    "порядок": Faction.A,
    "легион_порядка": Faction.A,
    "b": Faction.B,
    "культ": Faction.B,
    "пепел": Faction.B,
    "пепла": Faction.B,
    "культ_пепла": Faction.B,
    "c": Faction.C,
    "синдикат": Faction.C,
    "химера": Faction.C,
    "химеры": Faction.C,
    "синдикат_химеры": Faction.C,
    "шестерни": Faction.C,
    "синдикат_шестерён": Faction.C,
    "синдикат_шестерен": Faction.C,
    "d": Faction.D,
    "секта": Faction.D,
    "разлом": Faction.D,
    "секта_разлома": Faction.D,
}


@dataclass
class Resources:
    ore: int = 0
    fuel: int = 0
    seals: int = 0
    samples: int = 0

    def apply(self, gain: dict[str, int]) -> None:
        self.ore += gain.get("ore", 0)
        self.fuel += gain.get("fuel", 0)
        self.seals += gain.get("seals", 0)
        self.samples += gain.get("samples", 0)


@dataclass
class FactionState:
    faction: Faction
    resources: Resources = field(default_factory=Resources)
    arsenal: list[str] = field(default_factory=list)
    status: str | None = None
    intel_reserve: int = 0
    stream_impact: int = 0
    stream_wins: int = 0
    stream_activity: int = 0
    reputation: int = 0

    def format_status(self) -> str:
        items = ", ".join(self.arsenal) if self.arsenal else "пусто"
        status = self.status if self.status else "нет"
        return (
            f"{FACTION_NAMES[self.faction]}. "
            f"Ресурсы: руда {self.resources.ore}, топливо {self.resources.fuel}, "
            f"печати {self.resources.seals}, образцы {self.resources.samples}. "
            f"Арсенал: {items}. Статус: {status}. "
            f"Разведзапас: {self.intel_reserve}. "
            f"Импакт за стрим: {self.stream_impact}%. "
            f"Репутация: {plural_wins(self.reputation)}."
        )


@dataclass
class Player:
    nick: str
    faction: Faction | None = None
    xp: int = 0
    level: int = 1
    xp_this_stream: int = 0
    xp_hour_earned: int = 0
    xp_hour_started_at: float = 0.0
    last_xp_message_at: float = 0.0
    first_message_awarded: bool = False
    missions_participated: int = 0
    missions_won: int = 0
    intel_used: int = 0
    first_seen: float | None = None
    greeted: bool = False
    last_xp_multiplier: float = 1.0


def compute_level(xp: int) -> int:
    return max(1, xp // 500 + 1)


def compute_title(missions_participated: int, missions_won: int, intel_used: int) -> str:
    if missions_participated >= 100 and missions_won >= 10 and intel_used >= 3:
        return "Легенда"
    if missions_participated >= 50 and missions_won >= 5:
        return "Легионер"
    if missions_participated >= 10:
        return "Ветеран"
    return "Новичок"


def role_xp_multiplier(tags: dict[str, str]) -> float:
    badges = (tags.get("badges", "") or "").lower()
    badge_set = {b.split("/")[0] for b in badges.split(",") if b}
    mult = 1.0
    if "subscriber" in badge_set or "founder" in badge_set:
        mult += 0.2
    if "vip" in badge_set:
        mult += 0.3
    if "moderator" in badge_set or "broadcaster" in badge_set:
        mult += 0.4
    return round(mult, 2)


@dataclass
class Message:
    nick: str
    text: str
    tags: dict[str, str] = field(default_factory=dict)

    @property
    def is_moderator(self) -> bool:
        badges = self.tags.get("badges", "")
        return any(
            badge.startswith("broadcaster/") or badge.startswith("moderator/")
            for badge in badges.split(",")
        )

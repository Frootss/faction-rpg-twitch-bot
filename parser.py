"""Парсинг команд: префикс, токенайзер, алиасы. Без LLM."""

from __future__ import annotations

from dataclasses import dataclass
import unicodedata

from models import FACTION_ALIASES, Faction
from text_utils import normalize_faction_arg


@dataclass(frozen=True)
class Command:
    name: str
    args: tuple[str, ...]


class CommandParser:
    def __init__(self, prefix: str = "!") -> None:
        self.prefix = prefix

    def parse(self, text: str) -> Command | None:
        text = text.strip()
        if not text.startswith(self.prefix):
            return None
        parts = text[1:].split()
        if not parts:
            return None
        name = parts[0].lower()
        args = tuple(part.lower() for part in parts[1:])
        return Command(name=name, args=args)


def parse_faction(arg: str | None) -> Faction | None:
    """Общая нормализация фракции для всех команд с аргументом-фракцией.

    Проверяем кириллический алиас как есть (NFKC + lower), а также
    транслитерированный вариант (кириллические А/В/С → A/B/C).
    """
    if arg is None:
        return None
    plain = unicodedata.normalize("NFKC", arg).strip().lower().replace(" ", "_")
    return FACTION_ALIASES.get(plain) or FACTION_ALIASES.get(
        normalize_faction_arg(arg).replace(" ", "_")
    )


KNOWN_COMMANDS = frozenset({
    "вступить", "статус", "стоп", "старт",
    "атака", "оборона", "саботаж", "разведка", "потратить", "разбор",
    "рецепты", "крафт", "использовать",
    "сменить", "выдать_право", "сводка",
    "жертва", "ритуал", "порча",
})


def is_known(command: Command | None) -> bool:
    return command is not None and command.name in KNOWN_COMMANDS

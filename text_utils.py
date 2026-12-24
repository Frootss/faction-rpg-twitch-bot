"""Общие текстовые утилиты: склонение числительных и нормализация аргументов."""

from __future__ import annotations

import unicodedata


def pluralize(n: int, one: str, few: str, many: str) -> str:
    """Русское склонение: 1 минута, 2 минуты, 5 минут, 21 минута."""
    n_abs = abs(n) % 100
    n10 = n_abs % 10
    if 11 <= n_abs <= 14:
        return many
    if n10 == 1:
        return one
    if 2 <= n10 <= 4:
        return few
    return many


def plural_minutes(n: int) -> str:
    return f"{n} {pluralize(n, 'минута', 'минуты', 'минут')}"


def plural_participants(n: int) -> str:
    return f"{n} {pluralize(n, 'участник', 'участника', 'участников')}"


def plural_points(n: int) -> str:
    return f"{n} {pluralize(n, 'очко', 'очка', 'очков')}"


def plural_wins(n: int) -> str:
    return f"{n} {pluralize(n, 'победа', 'победы', 'побед')}"


_LATIN_FROM_CYRILLIC = str.maketrans({
    "А": "A", "а": "a",
    "В": "B", "в": "b",
    "С": "C", "с": "c",
    "Е": "E", "е": "e",
    "К": "K", "к": "k",
    "М": "M", "м": "m",
    "Н": "H", "н": "h",
    "О": "O", "о": "o",
    "Р": "P", "р": "p",
    "Т": "T", "т": "t",
    "У": "Y", "у": "y",
    "Х": "X", "х": "x",
})


def normalize_faction_arg(arg: str) -> str:
    """NFKC + lower + transliteration кириллических A/B/C для аргументов команд.

    Только для аргументов команд (!вступить, !сменить), не для ников.
    """
    value = unicodedata.normalize("NFKC", arg).strip().lower()
    return value.translate(_LATIN_FROM_CYRILLIC).replace("ё", "е")


BANNED_NICK_PARTS = (
    "nazi", "hitler", "fuck", "shit", "bitch", "slut", "retard",
    "пидор", "сука", "хуй", "бляд", "ебл", "наци", "гитлер",
    "самоуб", "суицид",
)


def sanitize_nick(nick: str) -> str:
    """Модерация ника для батчей: длина, @, базовый фильтр запрещённых слов."""
    clean = unicodedata.normalize("NFKC", nick).replace("@", "").strip()
    lowered = clean.lower().replace("ё", "е")
    if not clean:
        return "зритель"
    if any(part in lowered for part in BANNED_NICK_PARTS):
        return "зритель"
    if len(clean) > 30:
        clean = clean[:30] + "…"
    return clean

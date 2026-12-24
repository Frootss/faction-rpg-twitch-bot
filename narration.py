"""Атмосферные блоки сводки (3–5 вариантов, детерминированный выбор по seed)."""

from __future__ import annotations

import random

from mission import MissionResult
from models import FACTION_NAMES, Faction
from text_utils import plural_participants, plural_points

VERDICT_SUCCESS = (
    "Порог взят.",
    "Цель достигнута.",
    "Враг сломлен.",
    "Победа, оплаченная кровью.",
)
VERDICT_FAIL = (
    "Порог не взят.",
    "Цель ускользнула.",
    "Враг устоял.",
    "Поражение. Но не конец.",
)
VERDICT_COMPETITIVE = (
    "Победа, оплаченная кровью.",
    "Конкуренты повержены.",
    "Тьма назвала победителя.",
    "Соперник переигран.",
)
KEY_FACTOR_SUCCESS = (
    "Щит выдержал удар.",
    "Взрывчатка пробила брешь.",
    "Разведка не подвела.",
    "Последняя команда решила исход.",
    "Топливо сгорело не зря.",
    "Реликвия заглушила проклятие.",
)
KEY_FACTOR_FAIL = (
    "Не хватило {N} очков.",
    "Ресурсы кончились раньше времени.",
    "Соперник переиграл вас.",
    "Последняя команда не спасла.",
    "Тьма оказалась сильнее.",
)
BUFF_LINE = (
    "Следующая миссия: {STATUS}.",
    "Штабы готовятся: {STATUS}.",
    "На грядущий бой: {STATUS}.",
)
DEBUFF_LINE = (
    "Следующая миссия: {STATUS}.",
    "Тень ложится на отряд: {STATUS}.",
    "Долг оплачен: {STATUS}.",
)


def _pick(rng: random.Random, options: tuple[str, ...]) -> str:
    return rng.choice(options)


def format_summary(
    res: MissionResult,
    *,
    seed: int,
    participants: dict[Faction, int],
) -> str:
    rng = random.Random(seed)
    competitive = res.mission_type.family == "competitive"
    if competitive:
        verdict = _pick(rng, VERDICT_COMPETITIVE)
    elif "не взят" in res.verdict or "ускользнула" in res.verdict or "устоял" in res.verdict:
        verdict = _pick(rng, VERDICT_FAIL)
    else:
        verdict = _pick(rng, VERDICT_SUCCESS)

    impact_parts = []
    for f in Faction:
        count = participants.get(f, 0)
        label = plural_participants(count) if count else "0"
        impact_parts.append(f"{FACTION_NAMES[f]} {res.impact[f]}% ({label})")
    impact_line = "Импакт: " + ", ".join(impact_parts) + "."

    success = res.winner is not None or "взят" in res.verdict or "достигнута" in res.verdict or "сломлен" in res.verdict
    if success:
        key_factor = _pick(rng, KEY_FACTOR_SUCCESS)
    else:
        shortage = max(0, res.threshold - sum(l.total for l in res.lines))
        key_factor = _pick(rng, KEY_FACTOR_FAIL).format(N=plural_points(shortage))

    status_text = ", ".join(
        f"{FACTION_NAMES[f]}: {res.status_delta[f] or 'нейтрально'}"
        for f in Faction
    )
    status_line = _pick(rng, BUFF_LINE if success else DEBUFF_LINE).format(STATUS=status_text)

    return (
        f'Миссия "{res.mission_name}" завершена. {verdict} '
        f"{impact_line} {key_factor} {status_line}"
    )

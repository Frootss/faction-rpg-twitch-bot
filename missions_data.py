"""Справочники миссий: 6 типов, локации, 7 скрытых модификаторов."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MissionType:
    key: str
    title: str
    family: str  # "pve" | "competitive" | "mixed"
    flavor: str
    names: tuple[str, ...]


MISSION_TYPES: tuple[MissionType, ...] = (
    MissionType(
        key="assault",
        title="Штурм",
        family="pve",
        flavor="Тварь пробудилась в {LOCATION}. Её нужно остановить.",
        names=(
            "Тихий Шпиль", "Расколотый Улей", "Последний Бастион", "Кровавый Рассвет",
            "Рёв в Трущобах", "Зубья Войны", "Пепельный Штурм",
        ),
    ),
    MissionType(
        key="race",
        title="Гонка",
        family="competitive",
        flavor="Четыре фракции сойдутся в {LOCATION}. Один выйдет победителем.",
        names=(
            "Кубок Химер", "Гонка за Образцом", "Пепельная Тропа", "Кровавый Аукцион",
            "Забег к Бездне", "Сквозь Мясорубку", "Последний Рывок",
        ),
    ),
    MissionType(
        key="defense",
        title="Оборона",
        family="pve",
        flavor="Врата {LOCATION_GEN} под осадой. Держитесь.",
        names=(
            "Стена Пепла", "Последний Рубеж", "Ночь Долгого Крика", "Костяной Вал",
            "Твердыня Молчания", "Щит в Огне", "Кровавая Переправа",
        ),
    ),
    MissionType(
        key="sabotage",
        title="Саботаж",
        family="competitive",
        flavor="Тени {LOCATION} полны шёпота. Кто-то предаст.",
        names=(
            "Шёпот в Трубах", "Крысиный Путь", "Печать Предателя", "Нож в Спине",
            "Тихий Сговор", "Гниль изнутри", "Список Мёртвых",
        ),
    ),
    MissionType(
        key="dilemma",
        title="Дилемма",
        family="mixed",
        flavor="Порог близок. Но и соперники не дремлют.",
        names=(
            "Развилка Молчания", "Два Пути", "Выбор Пепла", "Цена Крови",
            "Или-Или", "Перекрёсток Теней", "Долг или Жизнь",
        ),
    ),
    MissionType(
        key="sacrifice",
        title="Жертва",
        family="pve",
        flavor="Тьма {LOCATION_GEN} требует платы. Кто заплатит?",
        names=(
            "Колодец Шёпота", "Плата Тени", "Немой Дозор", "Алтарь Крови",
            "Жертвенный Круг", "Последний Вздох", "Дар Бездне",
        ),
    ),
)

# Чередование по разделу 6.1
MISSION_CYCLE: tuple[str, ...] = (
    "assault", "race", "defense", "sabotage", "dilemma", "sacrifice",
)

# (именительный, предложный, родительный):
# «в {LOC_LOC}», «Врата {LOC_GEN} под осадой», «Тьма {LOC_GEN} требует платы»
LOCATIONS: tuple[tuple[str, str, str], ...] = (
    ("Тихий Шпиль", "Тихом Шпиле", "Тихого Шпиля"),
    ("Расколотый Улей", "Расколотом Улье", "Расколотого Улья"),
    ("Костяной Вал", "Костяном Вале", "Костяного Вала"),
    ("Пепельная Тропа", "Пепельной Тропе", "Пепельной Тропы"),
    ("Колодец Шёпота", "Колодце Шёпота", "Колодца Шёпота"),
    ("Алтарь Крови", "Алтаре Крови", "Алтаря Крови"),
    ("Твердыня Молчания", "Твердыне Молчания", "Твердыни Молчания"),
    ("Кровавая Переправа", "Кровавой Переправе", "Кровавой Переправы"),
    ("Немой Дозор", "Немом Дозоре", "Немого Дозора"),
    ("Жертвенный Круг", "Жертвенном Круге", "Жертвенного Круга"),
    ("Гниль изнутри", "Гнили изнутри", "Гнили изнутри"),
    ("Последний Вздох", "Последнем Вздохе", "Последнего Вздоха"),
)


@dataclass(frozen=True)
class HiddenModifier:
    key: str
    text: str
    target: str | None = None  # "attack" | "sabotage" | None
    percent: int = 0
    threshold_delta: int = 0
    conflict_group: str | None = None  # не более одного из группы на миссию


HIDDEN_MODIFIERS: tuple[HiddenModifier, ...] = (
    HiddenModifier("firepower", "Огневая мощь: +30% к атаке", "attack", 30),
    HiddenModifier("fog", "Туман: -20% к саботажу", "sabotage", -20),
    HiddenModifier("hidden_enemy", "Скрытый враг: +10 к порогу", threshold_delta=10, conflict_group="threshold"),
    HiddenModifier("low_threshold", "Порог ниже: -10", threshold_delta=-10, conflict_group="threshold"),
    HiddenModifier("high_threshold", "Порог выше: +10", threshold_delta=10, conflict_group="threshold"),
    HiddenModifier("fragile_target", "Хрупкая цель: +20% к атаке", "attack", 20),
    HiddenModifier("war_echo", "Эхо Войны: +10% к обороне, -10% к атаке", "attack", -10),
)

ENEMY_NAMES: tuple[str, ...] = (
    "Тень Бездны", "Пепельный Вервольф", "Железный Лич", "Костяной Колосс",
    "Шёпот Пустоты", "Гнойный Пророк",
)

FACT_TEMPLATES: dict[str, str] = {
    "firepower": "Миссия настроена на огонь: +30% к атаке.",
    "fog": "Туман глушит саботаж: -20% к саботажу.",
    "hidden_enemy": "В тени скрыт враг: {ENEMY_NAME}. Порог +10.",
    "low_threshold": "Порог ниже обычного: -10.",
    "high_threshold": "Порог выше обычного: +10.",
    "fragile_target": "Хрупкая цель: +20% к атаке, но провал = двойной дебаф.",
    "war_echo": "Эхо Войны: +10% к обороне, -10% к атаке.",
}

MODIFIER_BY_KEY = {m.key: m for m in HIDDEN_MODIFIERS}

ORDER_BASE: dict[str, int] = {
    "attack": 12,
    "defense": 8,
    "sabotage": 10,
}

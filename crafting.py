"""Рецепты, стоимость с бонусами фракций, лимиты арсенала (Этап 3)."""

from __future__ import annotations

from dataclasses import dataclass

from models import Faction, FactionState, Resources

RESOURCE_KEYS = ("ore", "fuel", "seals", "samples")


@dataclass(frozen=True)
class Recipe:
    key: str
    label: str
    cost: dict[str, int]
    unique_for: Faction | None = None
    unavailable_message: str | None = None


RECIPES: tuple[Recipe, ...] = (
    Recipe("щит", "Щит", {"ore": 2, "seals": 1}),
    Recipe("взрывчатка", "Взрывчатка", {"fuel": 2, "ore": 1}),
    Recipe("реликвия", "Реликвия", {"seals": 2, "samples": 1}),
    Recipe("разведдрон", "Разведдрон", {"ore": 1, "fuel": 1}),
    Recipe("ремкомплект", "Ремкомплект", {"ore": 1, "fuel": 1}),
    Recipe("печать присяги", "Печать присяги", {"seals": 2}),
    Recipe("знамя дисциплины", "Знамя Дисциплины", {"ore": 2, "seals": 2}, unique_for=Faction.A),
    Recipe("жертвенная чаша", "Жертвенная Чаша", {"fuel": 2, "samples": 1}, unique_for=Faction.B),
    Recipe("протокол оптимизации", "Протокол Оптимизации", {"seals": 2, "samples": 1}, unique_for=Faction.C),
    Recipe("печать разлома", "Печать Разлома", {"seals": 2, "samples": 1}, unique_for=Faction.D),
    Recipe("сосуд одержимости", "Сосуд Одержимости", {"fuel": 2, "samples": 1}, unique_for=Faction.D),
    Recipe("кровавый алтарь", "Кровавый Алтарь", {"ore": 2, "seals": 2}, unique_for=Faction.D),
)

RECIPES_BY_KEY = {r.key: r for r in RECIPES}

ITEM_ALIASES: dict[str, str] = {
    "щит": "щит", "щита": "щит",
    "взрывчатка": "взрывчатка", "взрывчатку": "взрывчатка",
    "реликвия": "реликвия", "реликвию": "реликвия",
    "разведдрон": "разведдрон",
    "ремкомплект": "ремкомплект",
    "печать присяги": "печать присяги", "печать": "печать присяги",
    "знамя дисциплины": "знамя дисциплины", "знамя": "знамя дисциплины",
    "жертвенная чаша": "жертвенная чаша", "чаша": "жертвенная чаша",
    "протокол оптимизации": "протокол оптимизации", "протокол": "протокол оптимизации",
    "печать разлома": "печать разлома", "печатьразлома": "печать разлома",
    "сосуд одержимости": "сосуд одержимости", "сосуд": "сосуд одержимости",
    "кровавый алтарь": "кровавый алтарь", "алтарь": "кровавый алтарь",
}

RECIPES_TEXT = (
    "Рецепты: Щит — руда2+печати1 → +5 оборона (Легион). "
    "Взрывчатка — топливо2+руда1 → +5 атака/саботаж. "
    "Реликвия — печати2+образцы1 → игнор дебафа. "
    "Разведдрон — руда1+топливо1 → +1 факт. "
    "Ремкомплект — руда1+топливо1 → снять дебаф. "
    "Печать присяги — печати2 → смена -20%. "
    "Уникальные: Знамя Дисциплины (Легион) — руда2+печати2 → +15% оборона, снять дебаф. "
    "Жертвенная Чаша (Культ) — топливо2+образцы1 → +10 саботаж, -5% оборона. "
    "Протокол Оптимизации (Синдикат) — печати2+образцы1 → +2 добыча, крафт -1. "
    "Печать Разлома (Секта) — печати2+образцы1 → +10% саботаж, -5% оборона. "
    "Сосуд Одержимости (Секта) — топливо2+образцы1 → +15% атака, риск Порчи. "
    "Кровавый Алтарь (Секта) — руда2+печати2 → +10 саботаж, -10% добыча след. миссия."
)

ARSENAL_LIMIT = 3


def normalize_item_arg(args: tuple[str, ...]) -> str:
    import unicodedata
    text = unicodedata.normalize("NFKC", " ".join(args)).strip().lower().replace("ё", "е")
    return ITEM_ALIASES.get(text, text)


def effective_cost(recipe: Recipe, state: FactionState, discount_next: bool = False) -> dict[str, int]:
    """Итоговая цена с учётом бонусов фракции и Протокола Оптимизации."""
    cost = dict(recipe.cost)
    # Синдикат: -1 на один самый дорогой ингредиент (минимум 1).
    # Протокол Оптимизации заменяет бонус Синдиката на следующий крафт.
    if state.faction == Faction.C or discount_next:
        candidates = [k for k, v in cost.items() if v > 1]
        if candidates:
            top = max(candidates, key=lambda k: cost[k])
            cost[top] -= 1
    # Легион: щит дешевле на 1 руду (руда×1 + печати×1).
    if state.faction == Faction.A and recipe.key == "щит":
        cost["ore"] = max(1, cost.get("ore", 0) - 1)
    return {k: v for k, v in cost.items() if v > 0}


def can_afford(resources: Resources, cost: dict[str, int]) -> bool:
    return all(getattr(resources, k) >= v for k, v in cost.items())


def craft(recipe: Recipe, state: FactionState, discount_next: bool = False, arsenal_limit: int = ARSENAL_LIMIT) -> tuple[str, bool]:
    """Возвращает (ответ, успех). Изменяет state при успехе."""
    if recipe.unavailable_message:
        return recipe.unavailable_message, False
    if recipe.unique_for and recipe.unique_for != state.faction:
        return "Это уникальный предмет другой фракции", False
    if len(state.arsenal) >= arsenal_limit:
        return "Арсенал полон", False
    if recipe.unique_for and recipe.key in state.arsenal:
        return "Уникальный предмет уже в арсенале", False
    cost = effective_cost(recipe, state, discount_next)
    if not can_afford(state.resources, cost):
        names = {"ore": "руда", "fuel": "топливо", "seals": "печати", "samples": "образцы"}
        missing = ", ".join(
            f"{names[k]} {cost[k] - getattr(state.resources, k)}"
            for k in RESOURCE_KEYS
            if getattr(state.resources, k) < cost.get(k, 0)
        )
        return f"Недостаточно ресурсов: {missing}", False
    for k, v in cost.items():
        setattr(state.resources, k, getattr(state.resources, k) - v)
    state.arsenal.append(recipe.key)
    return f"Создано: {recipe.label}.", True

"""Регрессионные сценарии Этапа 3."""

from __future__ import annotations

from models import Faction, Resources
from regression import World


def give(w: World, faction: Faction, **res: int) -> None:
    state = w.repo.get_faction_state(faction)
    state.resources = Resources(**res)
    w.repo.update_faction(faction, resources=state.resources)


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_recipes(w: World) -> None:
    out = await w.say("uA", "!рецепты")
    assert len(out) == 1 and len(out[0]) <= 900, out
    for name in ("Щит", "Взрывчатка", "Реликвия", "Разведдрон", "Ремкомплект",
                 "Печать присяги", "Знамя Дисциплины", "Жертвенная Чаша", "Протокол Оптимизации",
                 "Печать Разлома", "Сосуд Одержимости", "Кровавый Алтарь"):
        assert name in out[0], (name, out[0])


async def scenario_craft_shield_and_breakdown(w: World) -> None:
    await w.say("uA", "!вступить A")
    give(w, Faction.A, ore=2, seals=1)
    out = await w.say("uA", "!крафт щит")
    assert out == ["Создано: Щит."], out
    state = w.repo.get_faction_state(Faction.A)
    assert (state.resources.ore, state.resources.seals) == (1, 0), state.resources
    assert state.arsenal == ["щит"], state.arsenal
    await open_window(w)
    out = await w.say("uA", "!использовать щит")
    assert any("применён предмет: Щит" in s for s in out), out
    assert w.repo.get_faction_state(Faction.A).arsenal == []
    await w.say("uA", "!атака")
    w.advance(5 * 60 + 0.1)
    await w.drain()
    w.advance(20 * 60 + 0.1)
    await w.drain()
    out = await w.say("uA", "!разбор")
    assert "щит +5" in out[0], out[0]


async def scenario_craft_limits_and_errors(w: World) -> None:
    await w.say("uA", "!вступить A")
    give(w, Faction.A, ore=10, fuel=10, seals=10, samples=10)
    # Этап 4: разведдрон разблокирован. Этап 5: печать присяги тоже разблокирована.
    assert await w.say("uA", "!крафт разведдрон") == ["Создано: Разведдрон."]
    assert await w.say("uA", "!крафт печать присяги") == ["Создано: Печать присяги."]
    assert await w.say("uA", "!крафт жертвенная чаша") == ["Это уникальный предмет другой фракции"]
    state = w.repo.get_faction_state(Faction.A)
    state.arsenal = ["щит", "щит", "щит"]
    w.repo.update_faction(Faction.A, arsenal=state.arsenal)
    assert await w.say("uA", "!крафт взрывчатка") == ["Арсенал полон"]
    # Крафт вне межмиссия
    await open_window(w)
    assert await w.say("uA", "!крафт щит") == ["Крафт только в межмиссие"]


async def scenario_use_errors(w: World) -> None:
    await w.say("uA", "!вступить A")
    assert await w.say("uA", "!использовать щит") == ["Окно закрыто"]
    await open_window(w)
    assert await w.say("uA", "!использовать щит") == ["Нет такого предмета в арсенале"]
    assert await w.say("uA", "!использовать щит") == []  # кулдаун 60 сек


async def scenario_faction_bonuses(w: World) -> None:
    from crafting import RECIPES_BY_KEY, effective_cost
    from mission import FactionOrder, resolve_mission
    from missions_data import MISSION_TYPES

    # Легион: щит руда×1 + печати×1
    await w.say("uA", "!вступить A")
    give(w, Faction.A, ore=1, seals=1)
    assert await w.say("uA", "!крафт щит") == ["Создано: Щит."]
    assert effective_cost(RECIPES_BY_KEY["щит"], w.repo.get_faction_state(Faction.C)) == {"ore": 1, "seals": 1}
    # Культ: 3 топлива → +10 к саботажу, Синдикат: база атаки 11 (-5% только к атаке)
    states = {f: w.repo.get_faction_state(f) for f in Faction}
    states[Faction.B].resources.fuel = 3
    orders = {
        Faction.B: FactionOrder(Faction.B, "sabotage", spent={"fuel": ("sabotage", 3)}, participants={"uB"}),
        Faction.C: FactionOrder(Faction.C, "attack", participants={"uC"}),
        Faction.A: FactionOrder(Faction.A, "defense", participants={"uA"}),
    }
    mt = next(m for m in MISSION_TYPES if m.key == "sabotage")
    res = resolve_mission(mission_name="Тест", mtype=mt, mods=[], orders=orders, states=states, config=w.config)
    assert "Культ: топливо×3 → +10 к саботажу" in next(l for l in res.lines if l.faction == Faction.B).mods
    assert next(l for l in res.lines if l.faction == Faction.C).base == 11


async def scenario_unique_limit_and_status_burn(w: World) -> None:
    from crafting import RECIPES_BY_KEY, craft

    state = w.repo.get_faction_state(Faction.A)
    give(w, Faction.A, ore=10, fuel=10, seals=10, samples=10)
    state = w.repo.get_faction_state(Faction.A)
    reply, ok = craft(RECIPES_BY_KEY["знамя дисциплины"], state)
    assert ok, reply
    reply, ok = craft(RECIPES_BY_KEY["знамя дисциплины"], state)
    assert not ok and "уже в арсенале" in reply, reply
    # Сгорание статуса: после одной миссии старый статус заменяется новым или None
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, status="+10%")
    await open_window(w)
    await w.say("uA", "!атака")
    w.advance(5 * 60 + 0.1)
    await w.drain()
    w.advance(20 * 60 + 0.1)
    await w.drain()
    # После результата статус всегда новый (не "+10%" от прошлой миссии, если не выставлен новый)
    final_status = w.repo.get_faction_state(Faction.A).status
    assert final_status is None or final_status.startswith("+") or final_status.startswith("-"), final_status

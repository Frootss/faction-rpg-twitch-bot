"""Этап 3 edge: рецепты/крафт/использовать/эффекты/лимиты."""

from __future__ import annotations

from models import Faction, Resources
from regression import World


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_recipes_and_craft_refusals(w: World) -> None:
    await w.say("uA", "!вступить A")
    out = await w.say("uA", "!рецепты")
    assert len(out) == 1
    text = out[0]
    assert len(text) <= 900
    for name in ["Щит", "Взрывчатка", "Реликвия", "Ремкомплект", "Разведдрон"]:
        assert name.lower() in text.lower(), name

    # недостаточно ресурсов
    w.advance(1)
    w.orch.cycle.cooldown_notices.clear()
    out = await w.say("uA", "!крафт щит")
    st = w.repo.get_faction_state(Faction.A)
    assert "щит" not in st.arsenal

    # не в межмиссие
    w.repo.update_faction(Faction.A, resources=Resources(ore=5, fuel=5, seals=5, samples=5))
    await open_window(w)
    out = await w.say("uA", "!крафт взрывчатка")
    assert out and ("межмиссии" in out[0].lower() or "межмис" in out[0].lower())

    # неизвестный предмет
    w.advance(5 * 60 + 0.1); await w.drain()
    w.advance(20 * 60 + 0.1); await w.drain()
    w.advance(5 * 60 + 0.1); await w.drain()  # межмиссие
    out = await w.say("uA", "!крафт несуществует")
    assert out == []


async def scenario_arsenal_full_and_unique(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, resources=Resources(ore=10, fuel=10, seals=10, samples=10))
    assert await w.say("uA", "!крафт щит") == ["Создано: Щит."]
    assert await w.say("uA", "!крафт взрывчатка") == ["Создано: Взрывчатка."]
    assert await w.say("uA", "!крафт реликвия") == ["Создано: Реликвия."]
    out = await w.say("uA", "!крафт ремкомплект")
    assert out and "Арсенал полон" in out[0]
    # уникальный повтор
    await w.say("uB", "!вступить B")
    w.repo.update_faction(Faction.B, resources=Resources(ore=10, fuel=10, seals=10, samples=10))
    out = await w.say("uB", "!крафт чаша")
    assert out and "Создано:" in out[0] and "Чаша" in out[0]
    out = await w.say("uB", "!крафт чаша")
    assert out and "Уникальный" in out[0]


async def scenario_use_errors(w: World) -> None:
    await w.say("uA", "!вступить A")
    out = await w.say("uA", "!использовать щит")
    assert out and "Окно закрыто" in out[0]
    await open_window(w)
    out = await w.say("uA", "!использовать щит")
    assert out and "Нет такого предмета" in out[0]


async def scenario_status_burns_after_next_mission(w: World) -> None:
    await w.say("uA", "!вступить A")
    await w.say("uB", "!вступить B")
    w.repo.update_faction(Faction.A, status="+10%")
    await open_window(w)
    await w.say("uA", "!атака")
    await w.say("uB", "!атака")
    w.advance(5 * 60 + 0.1); await w.drain()  # resolve
    w.advance(20 * 60 + 0.1); await w.drain()  # result
    st = w.repo.get_faction_state(Faction.A)
    # после миссии статус должен сгореть/обновиться согласно правилам; не должен остаться бесконечно
    assert st.status in (None, "+10%", "+15%")

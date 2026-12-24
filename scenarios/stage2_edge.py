"""Этап 2 edge: склонения, кулдаун приказа, окно закрыто, потратить, последний приказ."""

from __future__ import annotations

from models import Faction, Resources
from regression import World


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_plurals_and_window(w: World) -> None:
    # окно закрыто
    await w.say("u1", "!вступить A")
    out = await w.say("u1", "!атака")
    assert out == ["Окно закрыто"] or (out and "Окно закрыто" in out[0])


async def scenario_pluralization_helpers(w: World) -> None:
    from text_utils import pluralize
    assert pluralize(1, "минута", "минуты", "минут") == "минута"
    assert pluralize(2, "минута", "минуты", "минут") == "минуты"
    assert pluralize(5, "минута", "минуты", "минут") == "минут"
    assert pluralize(1, "участник", "участника", "участников") == "участник"
    assert pluralize(2, "участник", "участника", "участников") == "участника"
    assert pluralize(5, "участник", "участника", "участников") == "участников"


async def scenario_order_too_early_and_switch(w: World) -> None:
    await w.say("uA", "!вступить A")
    await w.say("uB", "!вступить B")
    await open_window(w)
    out = await w.say("uA", "!атака")
    assert any("Зафиксировано" in s or "принят" in s.lower() for s in out), out
    # через 10 сек — слишком рано
    w.advance(10)
    out = await w.say("uA", "!оборона")
    assert out and "Слишком рано" in out[0]
    # через 35 сек — можно сменить
    w.advance(25)
    out = await w.say("uA", "!оборона")
    assert any("Зафиксировано" in s or "принят" in s.lower() for s in out), out


async def scenario_spend_zero_and_enough(w: World) -> None:
    await w.say("uA", "!вступить A")
    await open_window(w)
    w.orch.cycle.cooldown_notices.clear()
    await w.say("uA", "!потратить топливо на атаку")
    st0 = w.repo.get_faction_state(Faction.A)
    assert st0.resources.fuel == 0
    # выдадим ресурс
    st = w.repo.get_faction_state(Faction.A)
    st.resources.fuel = 2
    w.repo.update_faction(Faction.A, resources=st.resources)
    w.orch.cycle.cooldown_notices.clear()
    w.advance(31)
    await w.say("uA", "!потратить топливо на атаку")
    st2 = w.repo.get_faction_state(Faction.A)
    assert st2.resources.fuel == 1


async def scenario_last_order_bonus_marked(w: World) -> None:
    await w.say("uA", "!вступить A")
    await w.say("uB", "!вступить B")
    await open_window(w)
    await w.say("uA", "!атака")
    await w.say("uB", "!оборона")
    # uB делает последний приказ позже
    w.advance(35)
    out = await w.say("uB", "!атака")
    assert any("Зафиксировано" in s or "принят" in s.lower() for s in out), out
    # доводим до разбора
    w.advance(5 * 60)
    await w.drain()  # resolve
    w.advance(20 * 60 + 0.1)
    await w.drain()  # result
    out = await w.say("uA", "!разбор")
    assert out
    assert any("последняя команда +10%" in s or "последний приказ +10%" in s for s in out), out

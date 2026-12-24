"""Регрессионные сценарии Этапа 9: баланс 4 фракций."""

from __future__ import annotations

from models import Faction
from regression import World


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_syndicate_no_attack_penalty_on_sabotage(w: World) -> None:
    # Синдикат: -5% только к атаке, не к саботажу
    from mission import FactionOrder, resolve_mission
    from missions_data import MISSION_TYPES

    states = {f: w.repo.get_faction_state(f) for f in Faction}
    orders = {
        Faction.C: FactionOrder(Faction.C, "sabotage", participants={"uC"}),
    }
    mt = next(m for m in MISSION_TYPES if m.key == "sabotage")
    res = resolve_mission(mission_name="Тест", mtype=mt, mods=[], orders=orders, states=states, config=w.config)
    line = next(l for l in res.lines if l.faction == Faction.C)
    assert line.base == 10
    assert not any("-5%" in m for m in line.mods)


async def scenario_legion_shield_bonus(w: World) -> None:
    await w.say("uA", "!вступить A")
    st = w.repo.get_faction_state(Faction.A)
    st.resources.ore = 2
    st.resources.seals = 1
    w.repo.update_faction(Faction.A, resources=st.resources)
    out = await w.say("uA", "!крафт щит")
    assert out == ["Создано: Щит."]
    await open_window(w)
    await w.say("uA", "!использовать щит")
    await w.say("uA", "!оборона")
    w.advance(5 * 60 + 0.1)
    await w.drain()
    w.advance(20 * 60 + 0.1)
    await w.drain()
    out = await w.say("uA", "!разбор")
    assert "щит +5" in out[0]

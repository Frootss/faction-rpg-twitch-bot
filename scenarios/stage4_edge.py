"""Этап 4 edge: разведка вне окна, выбывание, запас потолок."""

from __future__ import annotations

from models import Faction
from regression import World


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_intel_outside_window(w: World) -> None:
    await w.say("uA", "!вступить A")
    out = await w.say("uA", "!разведка")
    assert out == ["Окно закрыто"] or (out and "Окно закрыто" in out[0])


async def scenario_intel_excluded_from_impact_and_loot(w: World) -> None:
    await w.say("uA", "!вступить A")
    await w.say("uB", "!вступить B")
    await open_window(w)
    await w.say("uA", "!разведка")
    await w.say("uB", "!атака")
    w.advance(5 * 60 + 0.1); await w.drain()  # resolve
    w.advance(20 * 60 + 0.1); await w.drain()  # result
    summary = w.sender.sent[-1]
    assert "Легион Порядка 0%" in summary
    st = w.repo.get_faction_state(Faction.A)
    # печать получена за разведку, но добыча миссии не выдана (impact 0)
    assert st.resources.seals >= 1


async def scenario_reserve_cap_3(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, intel_reserve=3)
    await open_window(w)
    await w.say("uA", "!разведка")
    w.advance(5 * 60 + 0.1); await w.drain()  # resolve/apply
    st = w.repo.get_faction_state(Faction.A)
    assert st.intel_reserve == 3

"""Cross-stage: взаимодействие этапов 1-7."""

from __future__ import annotations

from models import Faction, Resources
from regression import World

MOD = "broadcaster/1"


async def scenario_full_flow(w: World) -> None:
    # join
    out = await w.say("uA", "!вступить A")
    assert any("Легион Порядка" in s for s in out)
    await w.say("uB", "!вступить B")
    w.advance(31)

    # craft in intermission
    w.repo.update_faction(Faction.A, resources=Resources(ore=5, fuel=5, seals=5, samples=5))
    out = await w.say("uA", "!крафт щит")
    st = w.repo.get_faction_state(Faction.A)
    assert "щит" in st.arsenal or any("Создано" in s for s in out)

    # mission window + order
    w.advance(8 * 60 + 0.1); await w.drain()
    w.advance(2 * 60 + 0.1); await w.drain()
    out = await w.say("uA", "!атака")
    assert any("Зафиксировано" in s or "принят" in s.lower() for s in out)
    await w.say("uB", "!оборона")

    # resolve + result
    w.advance(5 * 60 + 0.1); await w.drain()
    w.advance(20 * 60 + 0.1); await w.drain()
    # межмиссие
    w.advance(5 * 60 + 0.1); await w.drain()

    # switch in intermission
    await w.say("mod", "!выдать_право uA", MOD)
    out = await w.say("uA", "!сменить C")
    assert any("Синдикат" in s for s in out)
    assert w.repo.get_player("uA").faction == Faction.C

    # summary by mod
    out = await w.say("mod", "!сводка", MOD)
    assert len(out) == 2
    assert "Репутация:" in out[1]

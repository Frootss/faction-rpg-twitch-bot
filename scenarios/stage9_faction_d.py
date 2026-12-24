"""Регрессионные сценарии Этапа 9: 4-я фракция (Секта Разлома)."""

from __future__ import annotations

from models import Faction
from regression import World


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_join_sect_and_status(w: World) -> None:
    out = await w.say("uD", "!вступить D")
    assert out == ["Присягнул: uD → Секта Разлома."], out
    out = await w.say("uD", "!статус")
    assert len(out) == 1
    assert "Секта Разлома" in out[0]
    assert "Ресурсы: руда 0, топливо 0, печати 0, образцы 0" in out[0]


async def scenario_sacrifice_only_sect(w: World) -> None:
    await w.say("uA", "!вступить A")
    await w.say("uD", "!вступить D")
    await open_window(w)
    out = await w.say("uA", "!жертва руда")
    assert out == ["Жертва доступна только Секте Разлома."], out

    # give resources to sect
    st = w.repo.get_faction_state(Faction.D)
    st.resources.ore = 3
    w.repo.update_faction(Faction.D, resources=st.resources)
    out = await w.say("uD", "!жертва руда")
    assert any("жертва принята" in s.lower() for s in out), out
    st2 = w.repo.get_faction_state(Faction.D)
    assert st2.resources.ore == 0


async def scenario_ritual_and_porcha(w: World) -> None:
    await w.say("uD", "!вступить D")
    await open_window(w)
    # no resources
    out = await w.say("uD", "!ритуал разлом")
    assert any("Недостаточно ресурсов" in s for s in out), out

    st = w.repo.get_faction_state(Faction.D)
    st.resources.fuel = 2
    st.resources.samples = 1
    w.repo.update_faction(Faction.D, resources=st.resources)
    out = await w.say("uD", "!ритуал разлом")
    assert any("ритуал" in s.lower() and "разлом" in s.lower() for s in out), out

    # porcha status command
    out = await w.say("uD", "!порча")
    assert len(out) == 1
    assert "Порчи нет" in out[0] or "Статус" in out[0]


async def scenario_four_factions_in_breakdown(w: World) -> None:
    for nick, f in (("uA","A"),("uB","B"),("uC","C"),("uD","D")):
        await w.say(nick, f"!вступить {f}")
    await open_window(w)
    await w.say("uA", "!атака")
    await w.say("uB", "!оборона")
    await w.say("uC", "!саботаж")
    await w.say("uD", "!атака")
    w.advance(5 * 60 + 0.1)
    await w.drain()
    w.advance(20 * 60 + 0.1)
    await w.drain()
    out = await w.say("uA", "!разбор")
    assert len(out) == 1
    b = out[0]
    assert b.count("База ") == 4
    assert "Секта Разлома" in b
    assert "Синдикат Химеры" in b

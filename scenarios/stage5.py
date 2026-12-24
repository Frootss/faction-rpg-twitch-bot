"""Регрессионные сценарии Этапа 5: смена фракции (ручной режим прав)."""

from __future__ import annotations

from models import Faction, Resources
from regression import World


async def scenario_switch_success_and_once(w: World) -> None:
    await w.say("uA", "!вступить A")
    # Дадим казне Легиона ресурсы и импакт
    w.repo.update_faction(Faction.A, resources=Resources(ore=5, fuel=5, seals=5, samples=2), impact_delta=42)
    before_impact = w.repo.get_faction_state(Faction.A).stream_impact
    # Выдаём право модератором
    out = await w.say("mod", "!выдать_право uA", "broadcaster/1")
    assert out == ["Право на смену выдано: ua (5 минут)."], out
    # Меняем фракцию в межмиссии (фаза WAIT)
    out = await w.say("uA", "!сменить B")
    assert len(out) == 1
    assert "отрёкся от Легион Порядка" in out[0]
    assert "Культ Пепла принял его" in out[0]
    # Фракция сменилась
    assert w.repo.get_player("uA").faction == Faction.B
    # Импакт старой фракции остался
    assert w.repo.get_faction_state(Faction.A).stream_impact == before_impact
    # Штраф -2/-2/-2 от казны источника
    st = w.repo.get_faction_state(Faction.A)
    assert (st.resources.ore, st.resources.fuel, st.resources.seals) == (3, 3, 3), st.resources
    # Повторная смена — отказ
    w.advance(61)
    out = await w.say("mod", "!выдать_право uA", "broadcaster/1")
    out2 = await w.say("uA", "!сменить C")
    combined = out + out2
    assert any("Смена возможна только один раз" in s for s in combined), combined


async def scenario_switch_denials(w: World) -> None:
    # Не присягнул
    out = await w.say("uX", "!сменить A")
    assert out == ["Ты ещё не присягнул. !вступить A/B/C/D"], out

    await w.say("uA", "!вступить A")
    # Нет права
    out = await w.say("uA", "!сменить B")
    assert out == ["Нет права на смену. Требуется 2500 Channel Points"], out

    # Не в межмиссие
    w.advance(61)
    await w.say("mod", "!выдать_право uA", "broadcaster/1")
    w.advance(8 * 60 + 0.1)
    await w.drain()  # announce
    w.advance(2 * 60 + 0.1)
    await w.drain()  # order window
    out = await w.say("uA", "!сменить B")
    assert out == ["Смена только в межмиссие"], out


async def scenario_seal_of_allegiance_reduces_penalty(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, resources=Resources(ore=5, fuel=5, seals=5, samples=0), arsenal=["печать присяги"])
    await w.say("mod", "!выдать_право uA", "broadcaster/1")
    out = await w.say("uA", "!сменить C")
    assert "Синдикат Химеры принял его" in out[0]
    st = w.repo.get_faction_state(Faction.A)
    # штраф -1/-1/-1 вместо -2/-2/-2, печать расходуется
    assert (st.resources.ore, st.resources.fuel, st.resources.seals) == (4, 4, 4), st.resources
    assert "печать присяги" not in st.arsenal

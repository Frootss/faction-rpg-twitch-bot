"""Этап 5 edge: права/смена/отказы/срок права."""

from __future__ import annotations

from models import Faction, Resources
from regression import World

MOD = "broadcaster/1"


async def scenario_grant_right_moderator_only(w: World) -> None:
    out = await w.say("viewer", "!выдать_право u1")
    assert out == []  # не модератор — молчание
    out = await w.say("mod", "!выдать_право u1", MOD)
    assert out == ["Право на смену выдано: u1 (5 минут)."]


async def scenario_switch_errors_and_expired_right(w: World) -> None:
    await w.say("uA", "!вступить A")
    # нет права
    out = await w.say("uA", "!сменить B")
    assert out == ["Нет права на смену. Требуется 2500 Channel Points"]
    # выдаём и истекаем
    w.advance(61)
    await w.say("mod", "!выдать_право uA", MOD)
    w.advance(5 * 60 + 1)
    out = await w.say("uA", "!сменить B")
    assert out == ["Нет права на смену. Требуется 2500 Channel Points"]


async def scenario_switch_penalty_and_impact_preserved(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, resources=Resources(ore=3, fuel=3, seals=3, samples=1), impact_delta=15)
    before = w.repo.get_faction_state(Faction.A).stream_impact
    await w.say("mod", "!выдать_право uA", MOD)
    out = await w.say("uA", "!сменить B")
    assert "отрёкся" in out[0]
    a = w.repo.get_faction_state(Faction.A)
    assert (a.resources.ore, a.resources.fuel, a.resources.seals) == (1, 1, 1)
    assert a.stream_impact == before
    assert w.repo.get_player("uA").faction == Faction.B

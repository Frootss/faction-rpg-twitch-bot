"""Этап 7 edge: сводка сброс, стоп/старт тишина."""

from __future__ import annotations

from models import Faction, Resources
from regression import World

MOD = "broadcaster/1"


async def scenario_summary_resets_only_stream_counters(w: World) -> None:
    w.repo.update_faction(Faction.A, resources=Resources(ore=9, fuel=8, seals=7, samples=6), arsenal=["зелье"], status="+10%", impact_delta=11, stream_wins_delta=3, stream_activity_delta=4, reputation_delta=5, intel_reserve=2)
    before = w.repo.get_faction_state(Faction.A)
    await w.say("mod", "!сводка", MOD)
    after = w.repo.get_faction_state(Faction.A)
    assert after.stream_impact == 0
    assert after.stream_wins == 0
    assert after.stream_activity == 0
    # не сброшены
    assert after.reputation == before.reputation == 5
    assert after.intel_reserve == before.intel_reserve == 2
    assert after.resources.ore == 9
    assert after.arsenal == ["зелье"]
    assert after.status == "+10%"


async def scenario_stop_silence_then_start_works(w: World) -> None:
    await w.say("mod", "!стоп", MOD)
    assert w.sender.sent == []
    # попытка приветствия молчит
    await w.orch.welcome()
    assert w.sender.sent == []
    await w.say("mod", "!старт", MOD)
    await w.orch.welcome()
    assert len(w.sender.sent) == 1

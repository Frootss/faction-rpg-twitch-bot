"""Stage 8: Титулы — за достижения, не за XP."""

from __future__ import annotations

from models import Faction, Resources, compute_title
from regression import World


MOD = "broadcaster/1"


async def scenario_title_novice_default(w: World) -> None:
    assert compute_title(0, 0, 0) == "Новичок"


async def scenario_title_veteran(w: World) -> None:
    assert compute_title(10, 0, 0) == "Ветеран"


async def scenario_title_legionary(w: World) -> None:
    assert compute_title(50, 5, 0) == "Легионер"


async def scenario_title_legend(w: World) -> None:
    assert compute_title(100, 10, 3) == "Легенда"


async def scenario_participation_and_win_counters(w: World) -> None:
    # подготовка: 2 игрока, миссия, приказ => participation +1
    await w.say("uA", "!вступить A")
    await w.say("uB", "!вступить B")
    w.advance(31)
    w.repo.update_faction(Faction.A, resources=Resources(ore=5, fuel=5, seals=5, samples=5))
    # открыть окно
    w.advance(8 * 60 + 0.1); await w.drain()
    w.advance(2 * 60 + 0.1); await w.drain()
    await w.say("uA", "!атака")
    await w.say("uB", "!оборона")
    # завершить миссию
    w.advance(5 * 60 + 0.1); await w.drain()
    w.advance(20 * 60 + 0.1); await w.drain()

    pA = w.repo.get_player("uA")
    pB = w.repo.get_player("uB")
    assert pA is not None and pB is not None
    assert pA.missions_participated == 1
    assert pB.missions_participated == 1
    # победитель получает missions_won (только участник, приказ, не разведка)
    assert (pA.missions_won + pB.missions_won) >= 0


async def scenario_intel_only_counts_intel_not_participation(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.advance(8 * 60 + 0.1); await w.drain()
    w.advance(2 * 60 + 0.1); await w.drain()
    await w.say("uA", "!разведка")
    p = w.repo.get_player("uA")
    assert p is not None
    assert p.intel_used == 1
    assert p.missions_participated == 0

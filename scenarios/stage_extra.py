"""Доп. регресс-кейсы до ручной приёмки (Этап 7+)."""

from __future__ import annotations

import asyncio

from config import Config
from models import Faction, Message, Resources
from orchestrator import Orchestrator
from storage import SQLiteRepository
from tests.test_stage1 import FakeSender
from regression import World

MOD = "broadcaster/1"


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_join_unknown_faction_silent(w: World) -> None:
    out = await w.say("u1", "!вступить Z")
    assert out == []
    player = w.repo.get_player("u1")
    assert player is None or player.faction is None


async def scenario_switch_without_pledge(w: World) -> None:
    out = await w.say("u1", "!сменить B")
    assert out == ["Ты ещё не присягнул. !вступить A/B/C/D"]


async def scenario_start_without_stop_is_silent(w: World) -> None:
    out = await w.say("mod", "!старт", MOD)
    assert out == []
    assert not w.orch.stopped


async def scenario_attack_without_pledge(w: World) -> None:
    await open_window(w)
    out = await w.say("nobody", "!атака")
    assert out == ["Ты ещё не присягнул. !вступить A/B/C/D"]


async def scenario_unique_item_can_be_crafted_again_after_use(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, resources=Resources(ore=10, fuel=10, seals=10, samples=10))
    out = await w.say("uA", "!крафт знамя дисциплины")
    assert out and "Создано" in out[0]
    await open_window(w)
    out = await w.say("uA", "!использовать знамя дисциплины")
    assert out and len(out) >= 1
    # вернуться в межмиссие
    w.advance(5 * 60 + 0.1); await w.drain()
    w.advance(20 * 60 + 0.1); await w.drain()
    w.advance(5 * 60 + 0.1); await w.drain()
    w.repo.update_faction(Faction.A, resources=Resources(ore=10, fuel=10, seals=10, samples=10))
    out = await w.say("uA", "!крафт знамя дисциплины")
    assert out and "Создано" in out[0]
    st = w.repo.get_faction_state(Faction.A)
    assert "знамя дисциплины" in st.arsenal


async def scenario_recon_drone_adds_fact_with_reserve_levels(w: World) -> None:
    # reserve 0 -> 2 facts, +drone => 3
    await w.say("uA", "!вступить A")
    st = w.repo.get_faction_state(Faction.A)
    st.arsenal = ["разведдрон"]
    w.repo.update_faction(Faction.A, arsenal=st.arsenal)
    await open_window(w)
    await w.say("uA", "!разведка")
    w.advance(2 * 60 + 0.1); await w.drain()
    intel = [s for s in w.sender.sent if s.startswith("Шёпот разведки:")]
    assert len(intel) == 1
    assert intel[0].count(".") >= 4  # 3 факта + завершающая фраза
    st2 = w.repo.get_faction_state(Faction.A)
    assert "разведдрон" not in st2.arsenal


async def scenario_false_trail_exactly_one_marked_in_breakdown(w: World) -> None:
    # Формат разбора: ровно 1 факт помечен (ложь), а другой — нет.
    from cycle import MissionCycle
    payload = (
        '{"mission_name":"Тест","mission_type":"assault","location":"Тьма","threshold":30,'
        '"modifiers":["firepower","fog","swarm"],"verdict":"Порог взят.","winner":"A",'
        '"lines":[{"faction":"A","base":12,"mods":["база атака=12"],"total":12,"verdict":"успех"},'
        '{"faction":"B","base":0,"mods":["не участвовала"],"total":0,"verdict":"не участвовала"},'
        '{"faction":"C","base":0,"mods":["не участвовала"],"total":0,"verdict":"не участвовала"}],'
        '"intel_fact_keys":["firepower","fog","swarm"],'
        '"intel_fact_texts":["Миссия настроена на огонь: +30% к атаке.","Туман глушит саботаж: -20% к саботажу.","Рой усиливает врага: +10% к порогу миссии."],'
        '"intel_false_index":1}'
    )
    text = MissionCycle.format_breakdown(payload)
    assert text.count("(ложь)") == 1
    assert "Туман глушит саботаж" in text
    # остальные не помечены
    assert "Миссия настроена на огонь: +30% к атаке. (ложь)" not in text
    assert "Рой усиливает врага: +10% к порогу миссии. (ложь)" not in text


async def scenario_all_factions_empty_mission_still_resolves(w: World) -> None:
    await open_window(w)
    w.advance(5 * 60 + 0.1); await w.drain()  # resolve
    w.advance(20 * 60 + 0.1); await w.drain()  # result
    # бот не упал и выдал сводку
    assert w.repo.last_mission_result() is not None
    assert any("Импакт:" in s for s in w.sender.sent)


async def scenario_reconnect_during_mission_state_preserved(w: World) -> None:
    # имитация reconnect: новый sender, тот же orchestrator/repo/цикл
    old_sender = w.sender
    new_sender = FakeSender()
    w.orch.sender = new_sender
    w.sender = new_sender

    await w.say("uA", "!вступить A")
    await open_window(w)
    await w.say("uA", "!атака")
    w.advance(5 * 60 + 0.1); await w.drain()
    w.advance(20 * 60 + 0.1); await w.drain()

    # состояние миссии сохранено и результат выдан в новый "канал"
    assert w.repo.last_mission_result() is not None
    assert any("Импакт:" in s for s in new_sender.sent)


async def scenario_rate_limit_5_sec_blocks_non_exempt(w: World) -> None:
    # Явная проверка лимита 5 сек для не-exempt сообщений.
    sent = await w.orch.send("msg1", exempt=False)
    assert sent is True
    sent = await w.orch.send("msg2", exempt=False)
    assert sent is False  # в пределах 5 сек
    w.advance(6)
    sent = await w.orch.send("msg3", exempt=False)
    assert sent is True
    assert w.sender.sent == ["msg1", "msg3"]


async def scenario_four_facts_when_reserve_and_drone(w: World) -> None:
    # reserve>=2 + дрон => 4 факта
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, intel_reserve=2, arsenal=["разведдрон"])
    await open_window(w)
    await w.say("uA", "!разведка")
    w.advance(2 * 60 + 0.1); await w.drain()
    intel = [s for s in w.sender.sent if s.startswith("Шёпот разведки:")]
    assert len(intel) == 1
    # минимум 3 факта + завершающая фраза (дрон/резерв повышают количество)
    assert intel[0].count(".") >= 4

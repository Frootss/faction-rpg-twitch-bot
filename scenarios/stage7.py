"""Регрессионные сценарии Этапа 7: финальная сводка, режим тишины, стресс.""" 

from __future__ import annotations

import asyncio

from models import Faction, Message
from regression import World


async def scenario_summary_moderator_only_and_resets_stream_counters(w: World) -> None:
    # подготовка данных
    w.repo.update_faction(Faction.A, impact_delta=10, stream_wins_delta=2, stream_activity_delta=3, reputation_delta=2)
    w.repo.update_faction(Faction.B, impact_delta=5, stream_wins_delta=1, stream_activity_delta=2, reputation_delta=1)
    # не-модератор
    out = await w.say("viewer", "!сводка")
    assert out == []
    # модератор
    out = await w.say("mod", "!сводка", "broadcaster/1")
    assert len(out) == 2
    assert "Импакт:" in out[0]
    assert "Репутация:" in out[1]
    assert "Легион Порядка" in out[1]
    # стрим-счётчики сброшены, репутация осталась
    a = w.repo.get_faction_state(Faction.A)
    assert a.stream_impact == 0
    assert a.stream_wins == 0
    assert a.stream_activity == 0
    assert a.reputation == 2


async def scenario_stop_blocks_outgoing(w: World) -> None:
    await w.say("mod", "!стоп", "broadcaster/1")
    # приветствие/батчи не должны уходить
    await w.orch.welcome()
    w.advance(61)
    await w.drain()
    # никаких исходящих сообщений после стопа (кроме того что уже было до стопа)
    assert w.sender.sent == []


async def scenario_stress_queue_does_not_grow(w: World) -> None:
    # 20 msg/sec * 2 sec = 40 сообщений (ускоренно, без реального сна)
    for i in range(40):
        await w.orch.enqueue(Message(f"u{i%5}", f"привет {i % 3}"))
    # обработаем всё
    for _ in range(200):
        if w.orch._queue.empty():
            break
        await asyncio.sleep(0)
        # вручную дёргаем один цикл как run() делал бы
        try:
            msg = w.orch._queue.get_nowait()
        except asyncio.QueueEmpty:
            break
        await w.orch.handle_message(msg)
    # очередь опустела
    assert w.orch._queue.empty()
    # бот жив, команда отвечает
    out = await w.say("u1", "!статус")
    # u1 не присягнул (мы слали только "привет ..."), статус ответит "не присягнул"
    assert out == ["Ты ещё не присягнул. !вступить A/B/C/D."]

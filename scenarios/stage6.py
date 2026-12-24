"""Регрессионные сценарии Этапа 6: антиспам, батчинг, первое сообщение."""

from __future__ import annotations

from regression import World


async def scenario_first_message_non_command_gets_invite_once(w: World) -> None:
    out = await w.say("viewer", "привет")
    assert len(out) == 1
    assert "!вступить A/B/C/D" in out[0]
    # повторное обычное сообщение — дубликат, молчим
    out2 = await w.say("viewer", "привет")
    assert out2 == []


async def scenario_first_message_command_no_invite(w: World) -> None:
    out = await w.say("viewer", "!статус")
    # команда сама отвечает, приветствия-приглашения нет
    assert out == ["Ты ещё не присягнул. !вступить A/B/C/D."]


async def scenario_join_batched(w: World) -> None:
    out = await w.say("viewer", "!вступить A")
    assert out == ["Присягнул: viewer → Легион Порядка."]


async def scenario_join_batch_collects_multiple(w: World) -> None:
    await w.say("u1", "!вступить A")
    # u2 вступает в том же окне батча — подтверждение отложено
    out2 = await w.say("u2", "!вступить B")
    assert out2 == []
    w.advance(31)
    # следующий батч-флаш по любому входящему событию/тику
    out3 = await w.say("u3", "привет")
    # должен содержать батч про u2 (и возможно приветствие u3)
    joined = " ".join(out3)
    assert "u2 → Культ Пепла" in joined, out3

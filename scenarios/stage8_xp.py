"""Stage 8: XP — начисление, потолок 200/стрим, пауза 90 сек, множители ролей."""

from __future__ import annotations

from models import Message
from regression import World


async def scenario_xp_first_message_any_including_command(w: World) -> None:
    # первое сообщение (команда) даёт +10
    await w.say("u1", "!статус")
    p = w.repo.get_player("u1")
    assert p is not None
    assert p.xp == 10
    # повторные команды не дают +10
    await w.say("u1", "!статус")
    p = w.repo.get_player("u1")
    assert p.xp == 10


async def scenario_xp_non_command_message_gives_4_with_cooldown(w: World) -> None:
    await w.say("u1", "привет")  # +10 первое +4 сообщение
    p = w.repo.get_player("u1")
    assert p.xp == 14
    # в пределах 90 сек не начисляется
    w.advance(30)
    await w.say("u1", "ещё сообщение")
    p = w.repo.get_player("u1")
    assert p.xp == 14
    # после 90 сек начисляется
    w.advance(61)
    await w.say("u1", "третье сообщение")
    p = w.repo.get_player("u1")
    assert p.xp == 18


async def scenario_xp_stream_cap_clamps(w: World) -> None:
    # даём почти потолок
    w.repo.ensure_player("u1", now=w.clock[0])
    w.repo.award_xp("u1", 195, now=w.clock[0], multiplier=1.0, stream_cap=200, kind="generic")
    p = w.repo.get_player("u1")
    assert p.xp_this_stream == 195
    # команда даст +10 первого сообщения, но clamp до 200
    await w.say("u1", "!статус")
    p = w.repo.get_player("u1")
    assert p.xp_this_stream == 200
    assert p.xp == 200


async def scenario_xp_not_awarded_when_spam_filtered(w: World) -> None:
    # спам (дубль + ссылка/капс может не набрать) — используем явный дубль с высоким скором
    await w.say("u1", "AAAAA AAAAA AAAAA http://spam.com @x @y")  # много признаков
    p = w.repo.get_player("u1")
    # сообщение отфильтровано spam scoring -> XP не начислен
    assert p is None or p.xp == 0


async def scenario_xp_role_multiplier_subscriber(w: World) -> None:
    # subscriber: x1.2 => 10*1.2 = 12
    msg = Message(nick="sub", text="!статус", tags={"badges": "subscriber/1"})
    await w.orch.handle_message(msg)
    p = w.repo.get_player("sub")
    assert p is not None
    assert p.xp == 12

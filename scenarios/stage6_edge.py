"""Этап 6 edge: приветствие/батчи/дубли/модерация ников."""

from __future__ import annotations

from regression import World


async def scenario_pledged_user_no_welcome(w: World) -> None:
    await w.say("u1", "!вступить A")
    w.advance(31)
    # уже присягнул — обычное сообщение не вызывает приветствия
    out = await w.say("u1", "привет")
    assert out == []


async def scenario_multiple_joins_batched_in_one_message(w: World) -> None:
    await w.say("u1", "!вступить A")  # первый батч ушёл (окно прошло с 0)
    # u2/u3 в пределах того же 30с окна — накапливаются
    await w.say("u2", "!вступить B")
    await w.say("u3", "!вступить C")
    assert not any("u2 →" in s for s in w.sender.sent[-2:])
    w.advance(31)
    out = await w.say("u4", "привет")
    joined = " ".join(out)
    assert "u2 → Культ Пепла" in joined
    assert "u3 → Синдикат Химеры" in joined


async def scenario_nick_moderation_in_batch(w: World) -> None:
    # длинный ник и @
    nick = "@VeryLongNickName_ThatIsOverThirtyChars"
    out = await w.say(nick, "!вступить A")
    assert out
    assert "@" not in out[0]
    assert "VeryLongNickName_ThatIsOverThi" in out[0] or "…" in out[0]


async def scenario_banned_nick_becomes_viewer(w: World) -> None:
    out = await w.say("bad_hitler_name", "!вступить A")
    assert out
    assert "зритель" in out[0].lower()
    assert "hitler" not in out[0].lower()

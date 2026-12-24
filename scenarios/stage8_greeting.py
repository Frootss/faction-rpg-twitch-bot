"""Stage 8: greeting / first stream."""

from __future__ import annotations

from regression import World


async def scenario_first_stream_extended_welcome(w: World) -> None:
    w.repo.set_first_stream_done(False)
    await w.orch.welcome()
    out = w.sender.sent
    assert len(out) == 1
    assert "\u0412\u043f\u0435\u0440\u0432\u044b\u0435?" in out[0]
    assert "!\u0432\u0441\u0442\u0443\u043f\u0438\u0442\u044c A" in out[0]
    assert "!\u0441\u0442\u0430\u0442\u0443\u0441" in out[0]


async def scenario_next_stream_standard_welcome_with_reputation(w: World) -> None:
    w.repo.set_first_stream_done(True)
    await w.orch.welcome()
    out = w.sender.sent
    assert len(out) == 1
    assert "\u0412\u043f\u0435\u0440\u0432\u044b\u0435?" not in out[0]
    assert "\u0422\u044c\u043c\u0430 \u043e\u0442\u0441\u0442\u0443\u043f\u0438\u043b\u0430." in out[0]
    assert "\u0420\u0435\u043f\u0443\u0442\u0430\u0446\u0438\u044f:" in out[0]


async def scenario_newcomer_first_non_command_gets_invite(w: World) -> None:
    w.repo.set_first_stream_done(True)
    await w.say("newbie", "\u043f\u0440\u0438\u0432\u0435\u0442 \u0447\u0430\u0442")
    w.advance(31)
    await w.drain()
    assert any("!\u0432\u0441\u0442\u0443\u043f\u0438\u0442\u044c" in s.lower() for s in w.sender.sent)
    p = w.repo.get_player("newbie")
    assert p is not None and p.greeted is True


async def scenario_pledged_user_no_welcome(w: World) -> None:
    w.repo.set_first_stream_done(True)
    await w.say("uA", "!\u0432\u0441\u0442\u0443\u043f\u0438\u0442\u044c A")
    await w.drain()
    w.advance(31)
    await w.drain()
    before = len(w.sender.sent)
    out = await w.say("uA", "\u043f\u0440\u0438\u0432\u0435\u0442")
    w.advance(31)
    await w.drain()
    assert out == []
    assert len(w.sender.sent) == before


async def scenario_command_from_newcomer_no_greeting(w: World) -> None:
    w.repo.set_first_stream_done(True)
    out = await w.say("u1", "!\u0441\u0442\u0430\u0442\u0443\u0441")
    assert out == ["\u0422\u044b \u0435\u0449\u0451 \u043d\u0435 \u043f\u0440\u0438\u0441\u044f\u0433\u043d\u0443\u043b. !\u0432\u0441\u0442\u0443\u043f\u0438\u0442\u044c A/B/C/D."]
    w.advance(31)
    await w.drain()
    assert not any(("\u0422\u044c\u043c\u0430" in s and "!\u0432\u0441\u0442\u0443\u043f\u0438\u0442\u044c A/B/C/D." in s and "\u0441\u0442\u0430\u0442\u0443\u0441" not in s.lower()) for s in w.sender.sent)
    p = w.repo.get_player("u1")
    assert p is not None and p.greeted is False

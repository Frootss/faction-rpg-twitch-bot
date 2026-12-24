"""Этап 1 edge: алиасы, повторный вступ, стоп/старт права."""

from __future__ import annotations

from regression import World

MOD = "broadcaster/1"


async def scenario_all_cyrillic_and_latin_aliases(w: World) -> None:
    cases = [
        ("u1", "!вступить легион", "Легион Порядка"),
        ("u2", "!вступить культ", "Культ Пепла"),
        ("u3", "!вступить синдикат", "Синдикат Химеры"),
        ("u4", "!вступить порядок", "Легион Порядка"),
        ("u5", "!вступить пепел", "Культ Пепла"),
        ("u6", "!вступить шестерни", "Синдикат Химеры"),
        ("u7", "!вступить а", "Легион Порядка"),
        ("u8", "!вступить А", "Легион Порядка"),
        ("u9", "!вступить A", "Легион Порядка"),
    ]
    for nick, cmd, expected in cases:
        out = await w.say(nick, cmd)
        assert any(expected in s for s in out), (cmd, out)
        w.advance(31)  # следующий батч


async def scenario_join_repeat_cooldown_and_wrong_faction(w: World) -> None:
    out = await w.say("u1", "!вступить A")
    assert "Присягнул:" in out[0]
    w.advance(31)
    out = await w.say("u1", "!вступить B")
    assert out == ["Ты уже присягнул: Легион Порядка. Смена — !сменить (позже)."]
    # повтор в кулдауне 10с — молчание
    out = await w.say("u1", "!вступить C")
    assert out == []
    # неверная фракция — молчание
    out = await w.say("u2", "!вступить Z")
    assert out == []


async def scenario_stop_start_permissions(w: World) -> None:
    # не-модератор
    assert await w.say("viewer", "!стоп") == []
    assert not w.orch.stopped
    # модератор
    await w.say("mod", "!стоп", MOD)
    assert w.orch.stopped
    # во время стопа команды молчат
    assert await w.say("viewer", "!статус") == []
    # не-модератор не может стартовать
    assert await w.say("viewer", "!старт") == []
    assert w.orch.stopped
    await w.say("mod", "!старт", MOD)
    assert not w.orch.stopped

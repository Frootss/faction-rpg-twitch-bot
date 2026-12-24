"""Регрессионные сценарии Этапа 2."""

from __future__ import annotations

from regression import World

MOD_BADGES = "broadcaster/1"


async def open_window(w: World) -> None:
    """Продвигает часы от старта до открытия окна приказов (8 + 2 мин)."""
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_announce_template_and_plural(w: World) -> None:
    await w.say("uA", "!вступить A")
    w.advance(8 * 60 + 0.1)
    await w.drain()
    announce = w.sender.sent[-1]
    assert announce.startswith('Миссия "'), announce
    assert "через 2 минуты." in announce, announce
    assert "Окно приказов — 5 минут." in announce, announce
    assert "Тип:" in announce, announce


async def scenario_order_confirm_closed_cooldown(w: World) -> None:
    await w.say("uA", "!вступить A")
    await open_window(w)
    out = await w.say("uA", "!атака")
    assert any("Легион Порядка: приказ — атака. Зафиксировано." in s for s in out), out
    w.advance(10.0)
    out = await w.say("uA", "!оборона")
    assert out == ["Слишком рано для смены приказа"], out
    w.advance(5 * 60 + 0.1)
    await w.drain()
    out = await w.say("uA", "!атака")
    assert out == ["Окно закрыто"], out


async def scenario_spend_insufficient_resources(w: World) -> None:
    await w.say("uA", "!вступить A")
    await open_window(w)
    out = await w.say("uA", "!потратить руду на оборону")
    assert out == ["Недостаточно ресурсов: руда 0"], out
    out2 = await w.say("uA", "!потратить руду на оборону")
    assert out2 == [], out2


async def scenario_result_summary_and_breakdown(w: World) -> None:
    for nick, faction in (("uA", "A"), ("uB", "B"), ("uC", "C")):
        await w.say(nick, f"!вступить {faction}")
    await open_window(w)
    await w.say("uA", "!атака")
    w.advance(0.1)
    await w.say("uB", "!оборона")
    w.advance(0.1)
    await w.say("uC", "!саботаж")
    w.advance(5 * 60 + 0.1)
    await w.drain()   # RESOLUTION
    w.advance(20 * 60 + 0.1)
    await w.drain()   # RESULT
    summary = w.sender.sent[-1]
    assert "Миссия" in summary and "завершена." in summary, summary
    assert "Импакт:" in summary and "(1 участник)" in summary, summary
    assert any(k in summary for k in (
        "Щит выдержал удар.", "Взрывчатка пробила брешь.", "Разведка не подвела.",
        "Последняя команда решила исход.", "Топливо сгорело не зря.",
        "Реликвия заглушила проклятие.", "Не хватило", "Ресурсы кончились",
        "Соперник переиграл вас.", "Последняя команда не спасла.", "Тьма оказалась сильнее.",
    )), summary
    assert any(k in summary for k in (
        "Следующая миссия:", "Тень ложится на отряд:", "Долг оплачен:",
        "Штабы готовятся:", "На грядущий бой:",
    )), summary
    out = await w.say("uA", "!разбор")
    assert len(out) == 1, out
    b = out[0]
    assert b.startswith("Разбор миссии "), b
    assert b.count("База ") == 4, b
    assert "Порог/соперник:" in b and "Вердикт:" in b, b
    assert "Скрытые модификаторы:" in b, b
    assert "Вердикт миссии:" in b, b


async def scenario_last_order_bonus(w: World) -> None:
    for nick, faction in (("uA", "A"), ("uB", "B")):
        await w.say(nick, f"!вступить {faction}")
    await open_window(w)
    await w.say("uA", "!атака")
    w.advance(0.1)
    await w.say("uB", "!саботаж")
    w.advance(5 * 60 + 0.1)
    await w.drain()
    res = w.orch.cycle.mission.result
    assert res.last_order_faction.value == "B"
    line_b = next(l for l in res.lines if l.faction.value == "B")
    assert "последняя команда +10%" in line_b.mods, line_b.mods

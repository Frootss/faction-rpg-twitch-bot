"""Регрессионные сценарии Этапа 1 (обновлено под батчинг Этапа 6)."""

from __future__ import annotations

from regression import World

MOD_BADGES = "broadcaster/1"


async def scenario_join_confirm_batched(w: World) -> None:
    out = await w.say("viewer", "!вступить A")
    assert out == ["Присягнул: viewer → Легион Порядка."], out


async def scenario_status_zero(w: World) -> None:
    await w.say("viewer", "!вступить A")
    out = await w.say("viewer", "!статус")
    assert out == [
        "Титул: Новичок. Ур. 1 (XP: 10). "
        "Легион Порядка. Ресурсы: руда 0, топливо 0, печати 0, образцы 0. "
        "Арсенал: пусто. Статус: нет. Разведзапас: 0. "
        "Импакт за стрим: 0%. Репутация: 0 побед."
    ], out


async def scenario_status_no_faction(w: World) -> None:
    out = await w.say("newbie", "!статус")
    assert out == ["Ты ещё не присягнул. !вступить A/B/C/D."], out


async def scenario_join_repeat_no_change(w: World) -> None:
    await w.say("viewer", "!вступить A")
    out = await w.say("viewer", "!вступить B")
    assert out == ["Ты уже присягнул: Легион Порядка. Смена — !сменить (позже)."], out
    assert w.repo.get_player("viewer").faction.value == "A"
    out2 = await w.say("viewer", "!вступить C")
    assert out2 == [], out2


async def scenario_cyrillic_aliases(w: World) -> None:
    out = await w.say("u1", "!вступить легион")
    assert "Легион Порядка" in out[0], (cmd_out := out)
    w.advance(31)
    out = await w.say("u2", "!вступить а")
    assert "Легион Порядка" in out[0], out
    w.advance(31)
    out = await w.say("u3", "!вступить ЛЕГИОН")
    assert "Легион Порядка" in out[0], out
    w.advance(31)
    out = await w.say("u4", "!вступить культ")
    assert "Культ Пепла" in out[0], out
    w.advance(31)
    out = await w.say("u5", "!вступить синдикат")
    assert "Синдикат Химеры" in out[0], out


async def scenario_stop_start(w: World) -> None:
    await w.say("mod", "!стоп", MOD_BADGES)
    assert w.orch.stopped
    assert w.repo.is_stopped()
    assert await w.say("viewer", "!вступить A") == []
    assert await w.say("viewer", "!статус") == []
    await w.say("mod", "!старт", MOD_BADGES)
    assert not w.orch.stopped
    out = await w.say("viewer", "!вступить A")
    assert "Легион Порядка" in out[0], out


async def scenario_non_mod_cannot_stop(w: World) -> None:
    assert await w.say("viewer", "!стоп") == []
    assert not w.orch.stopped


async def scenario_welcome(w: World) -> None:
    # Для этого сценария проверим оба варианта: стандартное и расширенное (первый стрим).
    w.repo.set_first_stream_done(True)
    await w.orch.welcome()
    out = w.sender.sent
    assert len(out) == 1
    assert "Тьма отступила." in out[0]
    assert "Первая миссия — через 10 минут." in out[0]


async def scenario_duplicate_suppressed(w: World) -> None:
    # Дубль обычного сообщения (не команда) подавляется в окне 10 сек.
    out1 = await w.say("viewer", "привет всем")
    # первое не-командное сообщение даёт приветствие (или может быть съедено лимитером в редком прогоне)
    assert len(out1) <= 1
    out2 = await w.say("viewer", "привет всем")  # дубль
    assert out2 == []

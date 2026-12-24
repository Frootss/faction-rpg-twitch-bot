"""Регрессионные сценарии Этапа 4: разведка, разведзапас, ложный след."""

from __future__ import annotations

from models import Faction
from regression import World


async def open_window(w: World) -> None:
    w.advance(8 * 60 + 0.1)
    await w.drain()
    w.advance(2 * 60 + 0.1)
    await w.drain()


async def scenario_intel_grants_seal_buff_and_reserve(w: World) -> None:
    await w.say("uA", "!вступить A")
    await w.say("uB", "!вступить B")
    await open_window(w)
    # uA разведывает
    out = await w.say("uA", "!разведка")
    assert any("приказ — разведка. Зафиксировано." in s for s in out), out
    await w.say("uB", "!атака")

    # Публикация фактов на 2-й минуте окна (за 3 мин до конца)
    w.advance(2 * 60 + 0.1)
    await w.drain()
    intel_msgs = [s for s in w.sender.sent if s.startswith("Шёпот разведки:")]
    assert len(intel_msgs) == 1, w.sender.sent
    assert "Решайте, пока окно не закрылось." in intel_msgs[0]

    # Закрытие окна → разрешение
    w.advance(3 * 60 + 0.1)
    await w.drain()  # RESOLUTION
    state_a = w.repo.get_faction_state(Faction.A)
    assert state_a.resources.seals == 1, state_a.resources
    assert state_a.intel_reserve == 1, state_a.intel_reserve
    assert state_a.status in ("+10%", "+15%"), state_a.status

    # Результат
    w.advance(20 * 60 + 0.1)
    await w.drain()  # RESULT
    summary = w.sender.sent[-1]
    assert "Импакт:" in summary
    # Разведчик выбывает — импакт 0
    assert "Легион Порядка 0%" in summary, summary


async def scenario_reserve_decays_and_warning(w: World) -> None:
    # Задаём запас у Легиона и прогоняем миссию без разведки
    await w.say("uA", "!вступить A")
    w.repo.update_faction(Faction.A, intel_reserve=2)
    # Анонс должен содержать предупреждение
    w.advance(8 * 60 + 0.1)
    await w.drain()
    announce_block = "\n".join(w.sender.sent[-3:])
    assert "Легион Порядка (запас 2): разведзапас тускнеет" in announce_block, announce_block
    # Окно, но без !разведка
    w.advance(2 * 60 + 0.1)
    await w.drain()
    await w.say("uA", "!атака")
    w.advance(5 * 60 + 0.1)
    await w.drain()  # RESOLUTION (проверка таяния)
    state_a = w.repo.get_faction_state(Faction.A)
    assert state_a.intel_reserve == 1, state_a.intel_reserve


async def scenario_recon_drone_auto_consumed_and_extra_fact(w: World) -> None:
    await w.say("uA", "!вступить A")
    # Дать дрон и ресурсы для окна не нужны
    state = w.repo.get_faction_state(Faction.A)
    state.arsenal = ["разведдрон"]
    w.repo.update_faction(Faction.A, arsenal=state.arsenal)
    await open_window(w)
    await w.say("uA", "!разведка")
    w.advance(2 * 60 + 0.1)
    await w.drain()
    intel_msgs = [s for s in w.sender.sent if s.startswith("Шёпот разведки:")]
    assert len(intel_msgs) == 1
    # Базово 2 факта + дрон = 3 (без запаса>=2)
    # Считаем предложения-факты грубо по количеству ключевых маркеров ":"/"." внутри
    msg = intel_msgs[0]
    # должно быть >= 3 фактов; проверяем что дрон съеден
    state = w.repo.get_faction_state(Faction.A)
    assert "разведдрон" not in state.arsenal, state.arsenal
    # 3 факта = три шаблонных предложения до "Решайте..."
    assert msg.count(".") >= 4, msg  # 3 факта + завершающая фраза


async def scenario_breakdown_marks_false_fact(w: World) -> None:
    # Проверяем форматирование ложного следа напрямую (детерминированная функция).
    from cycle import MissionCycle
    payload = (
        '{"mission_name":"Тест","mission_type":"assault","location":"Тьма","threshold":30,'
        '"modifiers":["firepower","fog"],"verdict":"Порог взят.","winner":"A",'
        '"lines":[{"faction":"A","base":12,"mods":["база атака=12"],"total":12,"verdict":"успех"},'
        '{"faction":"B","base":0,"mods":["не участвовала"],"total":0,"verdict":"не участвовала"},'
        '{"faction":"C","base":0,"mods":["не участвовала"],"total":0,"verdict":"не участвовала"}],'
        '"intel_fact_keys":["firepower","fog"],'
        '"intel_fact_texts":["Миссия настроена на огонь: +30% к атаке.","Туман глушит саботаж: -20% к саботажу."],'
        '"intel_false_index":1}'
    )
    text = MissionCycle.format_breakdown(payload)
    assert "Разведка:" in text
    assert "Туман глушит саботаж: -20% к саботажу. (ложь)" in text
    assert "Миссия настроена на огонь: +30% к атаке. (ложь)" not in text

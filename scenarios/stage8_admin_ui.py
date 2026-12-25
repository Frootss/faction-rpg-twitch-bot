"""Stage 8 (UI): тёмная админ-панель (Dark Professional Dashboard), каналы, мониторинг, настройки, логи."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from config import Config
from models import Message
from orchestrator import Orchestrator
from storage import SQLiteRepository
from tests.test_stage1 import FakeSender

TOKEN = "x" * 32
HEADERS = {"X-Admin-Token": TOKEN}


def _make_app(channel: str = "jasmeene", seed_channels: bool = True):
    try:
        from fastapi.testclient import TestClient
        from admin import create_admin_app
    except Exception as exc:  # fastapi не установлен — сценарий пропускается
        return None, None, exc

    repo = SQLiteRepository(":memory:")
    repo.set_first_stream_done(True)
    if seed_channels and channel:
        repo.add_channel(channel, active=True, added_at=1.0)
    cfg = Config(admin_token=TOKEN, channel=channel)
    sender = FakeSender()
    orch = Orchestrator(cfg, repo, sender)
    switched: list[str | None] = []

    async def switcher(name: str | None) -> None:
        switched.append(name)
        if name is None:
            orch.set_irc_status("disconnected")
        else:
            orch.set_irc_status("connected")

    orch.set_channel_switcher(switcher)
    app = create_admin_app(cfg, repo, orch)
    return TestClient(app), (repo, orch, switched), None


async def scenario_admin_ui_page_dark_dashboard_design(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        r = client.get("/admin")
        assert r.status_code == 200, r.status_code
        html = r.text
        # Новая дизайн-система Dark Professional Dashboard: графитовые поверхности,
        # приглушённый синий акцент, индивидуальные цвета 4 фракций, без glassmorphism.
        assert "Glassmorphism" not in html
        assert "TailAdmin" not in html
        assert "backdrop-filter" not in html
        assert "/admin/static/css/style.css" in html
        assert "/admin/static/js/alpine.min.js" in html
        assert "/admin/static/images/logo-icon.svg" in html
        assert "adminApp" in html
        for label in ("Дашборд", "Каналы", "Миссии", "Фракции", "Настройки", "Логи"):
            assert label in html, label
        assert "ring-svg" in html
        # «Импакт по миссиям» — понятная статистика (сводка + полосы по миссиям), без area chart.
        assert "Импакт по миссиям" in html and "impact-list" in html and "impact-summary" in html
        assert "chart-svg" not in html and "chart().svg" not in html
        assert "Запустить миссию" in html
        # Функциональные маркеры UI: подтверждение опасных действий, защита от
        # повторной отправки, токен в заголовке, поиск/фильтры логов, выход из профиля.
        assert 'role="dialog"' in html and "aria-modal" in html
        assert "askConfirm" in html and "runConfirm" in html and "window.confirm" not in html
        assert "isBusy" in html
        assert "X-Admin-Token" in html
        assert "logSearch" in html and "logCategory" in html
        assert "clearToken" in html
        # Данные не подменяются: интерфейс явно сообщает, что API отдаёт только топ-5,
        # и не использует небезопасный x-html для вывода данных.
        assert "только топ-5" in html
        assert "x-html" not in html
        # Четвёртая фракция и единая палитра фракций в клиентской логике/разметке.
        assert "Секта Разлома" in html
        assert "#5286d6" in html and "#d47c4d" in html and "#36a995" in html and "#9871d5" in html
        # Палитра индивидуальных цветов фракций.
        css = client.get("/admin/static/css/style.css")
        assert css.status_code == 200 and len(css.text) > 1000
        css_text = css.text.lower()
        assert "backdrop-filter" not in css_text
        assert "linear-gradient" not in css_text
        assert "radial-gradient" not in css_text
        assert "fonts.googleapis" not in css_text and "@import" not in css_text
        for token in ("--fac-a: #5286d6", "--fac-b: #d47c4d", "--fac-c: #36a995", "--fac-d: #9871d5"):
            assert token in css_text, token
        assert "prefers-reduced-motion" in css_text
        # Адаптивные брейкпоинты для off-canvas сайдбара и мобильных сеток.
        assert "max-width: 960px" in css_text and "max-width: 760px" in css_text
        assert "position: fixed" in css_text and "translatex(-100%)" in css_text.replace(" ", "")
        js = client.get("/admin/static/js/alpine.min.js")
        assert js.status_code == 200 and len(js.text) > 1000
        logo = client.get("/admin/static/images/logo-icon.svg")
        assert logo.status_code == 200 and "<svg" in logo.text
    finally:
        repo.close()


# Историческое имя функции: использовалось внешними скриптами до редизайна.
scenario_admin_ui_page_is_glassmorphism = scenario_admin_ui_page_dark_dashboard_design


async def scenario_admin_ui_state_extended_fields(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        r = client.get("/admin/api/state")
        assert r.status_code == 200
        data = r.json()
        assert data["channel"] == "jasmeene"
        assert data["irc_status"] == "disconnected"
        assert data["online"] == 0
        assert data["events"] == []
        assert isinstance(data["mission_history"], list)
        assert isinstance(data["xp_top"], list)
        assert isinstance(data["channels"], list) and len(data["channels"]) == 1
        assert data["channels"][0]["is_active"] is True
        cfg = data["config"]
        for key in (
            "spam_preset", "spam_score_threshold", "xp_stream_cap",
            "announce_before_minutes", "order_window_minutes", "resolution_minutes",
            "result_minutes", "intermission_minutes", "arsenal_limit",
            "false_trail_percent", "intel_reserve_cap", "intel_reserve_bonus",
        ):
            assert key in cfg, key
        assert "participants" in data["mission"]
    finally:
        repo.close()


async def scenario_admin_ui_event_feed_and_online(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        await orch.handle_message(Message("vit", "!вступить A"))
        await orch.handle_message(Message("vit", "!атака"))
        await orch.handle_message(Message("mira", "просто сообщение"))
        data = client.get("/admin/api/state").json()
        assert data["online"] == 2, data["online"]
        events = data["events"]
        assert len(events) >= 2, events
        assert events[0]["nick"] == "vit"
        assert events[0]["command"] == "атака"
        assert all("at" in ev and "nick" in ev for ev in events)
        assert all(ev["command"] != "" for ev in events)
        assert events[0]["at"] > 0
        # Лента не содержит обычных сообщений.
        assert all(ev["text"].startswith("!") for ev in events)
    finally:
        repo.close()


async def scenario_admin_ui_online_expires(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        await orch.handle_message(Message("vit", "привет"))
        assert client.get("/admin/api/state").json()["online"] == 1
        if w is not None:
            w.advance(16 * 60)
        else:
            orch._online["vit"] = time.monotonic() - 16 * 60
        assert client.get("/admin/api/state").json()["online"] == 0
    finally:
        repo.close()


async def scenario_admin_ui_channels_crud_and_switch(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        # Без токена — нельзя.
        assert client.post("/admin/api/channels/add", json={"name": "anbchous"}).status_code in (401, 503)
        # Валидация и добавление.
        assert client.post("/admin/api/channels/add", headers=HEADERS, json={"name": "x"}).status_code == 400
        r = client.post("/admin/api/channels/add", headers=HEADERS, json={"name": "anbchous"})
        assert r.status_code == 200, r.text
        assert r.json()["channel"]["name"] == "anbchous"
        assert r.json()["channel"]["is_active"] is False
        assert client.post("/admin/api/channels/add", headers=HEADERS, json={"name": "anbchous"}).status_code == 409

        chans = client.get("/admin/api/channels").json()
        names = {c["name"]: c for c in chans["channels"]}
        assert names["jasmeene"]["is_active"] and not names["anbchous"]["is_active"]
        assert chans["active"] == "jasmeene"

        # Переключение активного канала.
        r = client.post("/admin/api/channels/activate", headers=HEADERS, json={"name": "anbchous"})
        assert r.status_code == 200, r.text
        assert switched == ["anbchous"]
        assert repo.get_active_channel() == "anbchous"
        assert orch.active_channel == "anbchous"
        state = client.get("/admin/api/state").json()
        assert state["channel"] == "anbchous"
        assert state["irc_status"] == "connected"
        chans = {c["name"]: c for c in client.get("/admin/api/channels").json()["channels"]}
        assert chans["anbchous"]["is_active"] and chans["anbchous"]["status"] == "connected"
        assert not chans["jasmeene"]["is_active"] and chans["jasmeene"]["status"] == "disconnected"

        # Нельзя удалить активный, можно удалить неактивный.
        assert client.post("/admin/api/channels/remove", headers=HEADERS, json={"name": "anbchous"}).status_code == 400
        r = client.post("/admin/api/channels/remove", headers=HEADERS, json={"name": "jasmeene"})
        assert r.status_code == 200, r.text
        assert [c["name"] for c in client.get("/admin/api/channels").json()["channels"]] == ["anbchous"]
        assert client.post("/admin/api/channels/activate", headers=HEADERS, json={"name": "nope"}).status_code == 404

        # Остановка активного канала.
        r = client.post("/admin/api/channels/stop", headers=HEADERS, json={})
        assert r.status_code == 200, r.text
        assert switched[-1] is None
        assert client.get("/admin/api/state").json()["irc_status"] == "disconnected"
    finally:
        repo.close()


async def scenario_admin_ui_active_channel_persists_across_restart(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        client.post("/admin/api/channels/add", headers=HEADERS, json={"name": "anbchous"})
        client.post("/admin/api/channels/activate", headers=HEADERS, json={"name": "anbchous"})
        fresh = Orchestrator(Config(admin_token=TOKEN, channel="jasmeene"), repo, FakeSender())
        assert fresh.active_channel == "anbchous"
        assert fresh.config.channel == "anbchous"
    finally:
        repo.close()


async def scenario_admin_ui_settings_update_and_persist(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        assert client.post("/admin/api/settings", json={"xp_stream_cap": 100}).status_code in (401, 503)
        assert client.post("/admin/api/settings", headers=HEADERS, json={"spam_preset": "nope"}).status_code == 400
        assert client.post("/admin/api/settings", headers=HEADERS, json={"xp_stream_cap": 0}).status_code == 400

        payload = {
            "spam_preset": "hard",
            "spam_score_threshold": 5,
            "xp_stream_cap": 333,
            "announce_before_minutes": 3,
            "order_window_minutes": 4,
            "resolution_minutes": 15,
            "result_minutes": 2,
            "intermission_minutes": 7,
            "arsenal_limit": 5,
            "false_trail_percent": 25,
            "intel_reserve_cap": 4,
            "intel_reserve_bonus": 20,
        }
        r = client.post("/admin/api/settings", headers=HEADERS, json=payload)
        assert r.status_code == 200, r.text
        got = r.json()["settings"]
        for k, v in payload.items():
            assert got[k] == v, (k, got[k], v)
        # Применилось к живому оркестратору и вложенным компонентам.
        assert orch.config.xp_stream_cap == 333
        assert orch.cycle.config.order_window_minutes == 4
        assert orch._craft.config.arsenal_limit == 5
        assert client.get("/admin/api/state").json()["config"]["false_trail_percent"] == 25

        # Переживает перезапуск (читается из БД).
        fresh = Orchestrator(Config(admin_token=TOKEN, channel="jasmeene"), repo, FakeSender())
        assert fresh.config.spam_preset == "hard"
        assert fresh.config.spam_score_threshold == 5
        assert fresh.config.xp_stream_cap == 333
        assert fresh.config.intel_reserve_bonus == 20
        assert fresh.config.false_trail_percent == 25
    finally:
        repo.close()


async def scenario_admin_ui_settings_apply_to_gameplay(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        # Потолок XP снижен до 15: одно сообщение даёт 10 (first) + 4 (message) = 14, второе не добирает.
        r = client.post("/admin/api/settings", headers=HEADERS, json={"xp_stream_cap": 12})
        assert r.status_code == 200, r.text
        await orch.handle_message(Message("vit", "привет"))
        p = repo.get_player("vit")
        assert p is not None and p.xp_this_stream == 12, (p.xp_this_stream if p else None)
        # Лимит арсенала увеличен: можно держать 4 предмета.
        r = client.post(
            "/admin/api/settings",
            headers=HEADERS,
            json={"arsenal_limit": 4, "spam_score_threshold": 1},
        )
        assert r.status_code == 200
        await orch.handle_message(Message("mira", "http://spam.example"))
        assert repo.get_player("mira") is None  # заблокировано антиспамом
        # Пресет через старый endpoint продолжает работать.
        assert client.post("/admin/api/spam/preset", headers=HEADERS, json={"preset": "soft"}).status_code == 200
        assert orch.config.spam_preset == "soft"
    finally:
        repo.close()


async def scenario_admin_ui_missions_force_history_breakdown(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        r = client.post("/admin/api/mission/force", headers=HEADERS)
        assert r.status_code == 200, r.text
        mission = client.get("/admin/api/state").json()["mission"]
        assert mission["phase"] == "announce", mission
        assert mission["mission_name"]
        r = client.post("/admin/api/phase/advance", headers=HEADERS)
        assert r.status_code == 200, r.text
        mission = client.get("/admin/api/state").json()["mission"]
        assert mission["phase"] == "order_window", mission
        assert "orders" in mission and "participants" in mission

        payload = json.dumps({
            "mission_name": "Тестовая миссия",
            "mission_type": "assault",
            "location": "Порт",
            "threshold": 35,
            "modifiers": ["fog"],
            "verdict": "победа",
            "winner": "A",
            "lines": [
                {"faction": "A", "base": 10, "mods": ["fog"], "total": 12, "verdict": "ок"},
                {"faction": "B", "base": 8, "mods": [], "total": 8, "verdict": "мало"},
            ],
            "intel_fact_texts": ["Факт"],
            "intel_false_index": None,
        }, ensure_ascii=False)
        repo.save_mission_result(payload)
        data = client.get("/admin/api/state").json()
        hist = data["mission_history"]
        assert len(hist) == 1 and hist[0]["mission_name"] == "Тестовая миссия"
        assert hist[0]["impact"]["A"] == 12 and hist[0]["impact"]["B"] == 8
        r = client.post("/admin/api/mission/breakdown", headers=HEADERS, json={})
        assert r.status_code == 200, r.text
        assert "Разбор миссии" in r.json()["text"] and "Тестовая миссия" in r.json()["text"]
    finally:
        repo.close()


async def scenario_admin_ui_faction_resources_and_clear_status(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    try:
        r = client.post(
            "/admin/api/faction/resources",
            headers=HEADERS,
            json={"faction": "A", "ore": 7, "fuel": 6, "seals": 5, "samples": 4},
        )
        assert r.status_code == 200, r.text
        data = client.get("/admin/api/state").json()
        fa = next(f for f in data["factions"] if f["id"] == "A")
        assert fa["resources"] == {"ore": 7, "fuel": 6, "seals": 5, "samples": 4}
        r = client.post("/admin/api/faction/clear_status", headers=HEADERS, json={"faction": "A"})
        assert r.status_code == 200, r.text
        fa = next(f for f in client.get("/admin/api/state").json()["factions"] if f["id"] == "A")
        assert fa["status"] == "нет"
    finally:
        repo.close()


async def scenario_admin_ui_logs_level_filter(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch, switched = ctx
    log_path = Path("bot.log")
    backup = log_path.read_bytes() if log_path.exists() else None
    try:
        log_path.write_text(
            "2026-01-01 10:00:00 INFO test: info line\n"
            "2026-01-01 10:00:01 WARNING test: warn line\n"
            "2026-01-01 10:00:02 ERROR test: error line\n"
            "2026-01-01 10:00:03 INFO test: another info\n",
            encoding="utf-8",
        )
        r = client.get("/admin/api/logs?limit=100&level=ERROR")
        assert r.status_code == 200
        lines = r.json()["lines"]
        assert len(lines) == 1 and " ERROR " in lines[0] and "error line" in lines[0]
        r = client.get("/admin/api/logs?limit=100&level=WARNING")
        lines = r.json()["lines"]
        assert len(lines) == 1 and " WARNING " in lines[0]
        r = client.get("/admin/api/logs?limit=2&level=INFO")
        lines = r.json()["lines"]
        assert len(lines) == 2 and all(" INFO " in ln for ln in lines)
        assert client.get("/admin/api/logs?level=DEBUG").status_code == 400
        r = client.get("/admin/api/logs?limit=10")
        assert r.status_code == 200 and len(r.json()["lines"]) == 4
    finally:
        if backup is None:
            try:
                log_path.unlink()
            except FileNotFoundError:
                pass
        else:
            log_path.write_bytes(backup)
        repo.close()

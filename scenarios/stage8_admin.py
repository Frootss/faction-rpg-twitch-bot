"""Stage 8: admin API (минимальные проверки)."""

from __future__ import annotations

import asyncio

from config import Config
from orchestrator import Orchestrator
from storage import SQLiteRepository
from tests.test_stage1 import FakeSender


def _make_app():
    try:
        from fastapi.testclient import TestClient
        from admin import create_admin_app
    except Exception as e:
        return None, None, e

    repo = SQLiteRepository(":memory:")
    repo.set_first_stream_done(True)
    cfg = Config(admin_token="x" * 32)
    sender = FakeSender()
    orch = Orchestrator(cfg, repo, sender)
    app = create_admin_app(cfg, repo, orch)
    return TestClient(app), (repo, orch), None


async def scenario_admin_state_returns_json(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return  # fastapi не установлен — пропускаем
    repo, orch = ctx
    try:
        r = client.get("/admin/api/state")
        assert r.status_code == 200
        data = r.json()
        assert "factions" in data
        assert "mission" in data
        assert "top_players" in data
        # В игровой системе четыре фракции (A, B, C, D); API отдаёт все четыре
        # с одинаковым набором полей.
        factions = data["factions"]
        assert [f["id"] for f in factions] == ["A", "B", "C", "D"]
        expected_keys = {
            "id", "name", "resources", "arsenal", "status",
            "intel_reserve", "stream_impact", "stream_wins", "reputation",
        }
        for f in factions:
            assert set(f.keys()) >= expected_keys, f["id"]
            assert set(f["resources"].keys()) >= {"ore", "fuel", "seals", "samples"}, f["id"]
        assert factions[3]["name"] == "Секта Разлома"
    finally:
        repo.close()


async def scenario_admin_write_requires_token(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch = ctx
    try:
        r = client.post("/admin/api/stop")
        assert r.status_code in (401, 503)
        r2 = client.post("/admin/api/stop", headers={"X-Admin-Token": "x" * 32})
        assert r2.status_code == 200
        assert r2.json()["ok"] is True
    finally:
        repo.close()


async def scenario_admin_simulate_queues_message(w=None) -> None:
    client, ctx, err = _make_app()
    if client is None:
        return
    repo, orch = ctx
    try:
        r = client.post("/admin/api/simulate", headers={"X-Admin-Token": "x" * 32}, json={"nick": "viewer1", "text": "!вступить A"})
        assert r.status_code == 200
        # обработаем очередь
        msg = await asyncio.wait_for(orch._queue.get(), timeout=1)
        assert msg.nick == "viewer1"
        assert msg.text == "!вступить A"
    finally:
        repo.close()

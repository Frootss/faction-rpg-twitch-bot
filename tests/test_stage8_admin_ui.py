"""Юнит-тесты Этапа 8 (UI): каналы, настройки, мониторинг, история миссий."""

from __future__ import annotations

import asyncio
import json
import unittest

from config import Config
from models import Message
from orchestrator import Orchestrator, coerce_setting
from storage import SQLiteRepository


class DummySender:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)


class ChannelRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")

    def tearDown(self):
        self.repo.close()

    def test_channels_crud_and_active_flag(self):
        self.assertIsNone(self.repo.get_active_channel())
        self.assertTrue(self.repo.add_channel("jasmeene", active=True, added_at=1.0))
        self.assertTrue(self.repo.add_channel("anbchous", added_at=2.0))
        self.assertFalse(self.repo.add_channel("anbchous", added_at=3.0))
        self.assertEqual(self.repo.get_active_channel(), "jasmeene")
        self.assertTrue(self.repo.activate_channel("anbchous"))
        self.assertEqual(self.repo.get_active_channel(), "anbchous")
        active = {c["name"]: c for c in self.repo.list_channels()}
        self.assertTrue(active["anbchous"]["is_active"])
        self.assertFalse(active["jasmeene"]["is_active"])
        # Активный канал удалить нельзя, неактивный — можно.
        self.assertFalse(self.repo.remove_channel("anbchous"))
        self.assertTrue(self.repo.remove_channel("jasmeene"))
        self.assertEqual([c["name"] for c in self.repo.list_channels()], ["anbchous"])
        self.repo.update_channel_status("anbchous", "connected")
        self.assertEqual(self.repo.get_channel("anbchous")["status"], "connected")

    def test_recent_mission_results_impact(self):
        for i in range(3):
            payload = json.dumps({
                "mission_name": f"М{i}",
                "mission_type": "assault",
                "verdict": "ок",
                "winner": "A",
                "lines": [{"faction": "A", "total": 10 + i}, {"faction": "B", "total": 5}],
            }, ensure_ascii=False)
            self.repo.save_mission_result(payload)
        hist = self.repo.recent_mission_results(limit=2)
        self.assertEqual(len(hist), 2)
        self.assertEqual(hist[0]["mission_name"], "М2")  # новые первыми
        self.assertEqual(hist[0]["impact"], {"A": 12, "B": 5})


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")
        self.repo.set_first_stream_done(True)
        self.repo.add_channel("jasmeene", active=True, added_at=1.0)
        self.cfg = Config(admin_token="x" * 32, channel="jasmeene")
        self.orch = Orchestrator(self.cfg, self.repo, DummySender())

    def tearDown(self):
        self.repo.close()

    def test_settings_update_apply_and_persist(self):
        updated = self.orch.update_settings({
            "spam_preset": "hard",
            "spam_score_threshold": 7,
            "xp_stream_cap": 555,
            "arsenal_limit": 6,
            "false_trail_percent": 33.5,
            "intel_reserve_cap": 5,
            "intel_reserve_bonus": 25,
            "announce_before_minutes": 1,
            "order_window_minutes": 2,
            "resolution_minutes": 3,
            "result_minutes": 4,
            "intermission_minutes": 8,
        })
        self.assertEqual(updated["xp_stream_cap"], 555)
        self.assertEqual(self.orch.config.xp_stream_cap, 555)
        self.assertEqual(self.orch.cycle.config.order_window_minutes, 2)
        self.assertEqual(self.orch._craft.config.arsenal_limit, 6)
        fresh = Orchestrator(Config(admin_token="x" * 32, channel="jasmeene"), self.repo, DummySender())
        self.assertEqual(fresh.config.spam_score_threshold, 7)
        self.assertEqual(fresh.config.false_trail_percent, 33.5)
        self.assertEqual(fresh.config.intel_reserve_bonus, 25)

    def test_settings_validation(self):
        for bad in (
            {"spam_preset": "ultra"},
            {"spam_score_threshold": -1},
            {"xp_stream_cap": "abc"},
            {"false_trail_percent": 101},
            {"unknown_key": 1},
        ):
            with self.assertRaises(ValueError):
                self.orch.update_settings(bad)
        self.assertEqual(coerce_setting("arsenal_limit", "4"), 4)
        self.assertEqual(coerce_setting("false_trail_percent", "12.5"), 12.5)

    def test_active_channel_hydrates_from_db(self):
        self.repo.add_channel("anbchous", added_at=2.0)
        self.repo.activate_channel("anbchous")
        fresh = Orchestrator(Config(admin_token="x" * 32, channel="jasmeene"), self.repo, DummySender())
        self.assertEqual(fresh.active_channel, "anbchous")
        self.assertEqual(fresh.config.channel, "anbchous")

    def test_events_and_online_monitoring(self):
        async def run():
            await self.orch.handle_message(Message("vit", "!вступить A"))
            await self.orch.handle_message(Message("vit", "!атака"))
            await self.orch.handle_message(Message("mira", "привет"))
        asyncio.run(run())
        self.assertEqual(self.orch.online_count, 2)
        events = self.orch.recent_events(limit=10)
        self.assertGreaterEqual(len(events), 2)
        self.assertEqual(events[0]["command"], "атака")
        self.assertEqual(events[0]["nick"], "vit")
        self.assertTrue(all(e["text"].startswith("!") for e in events))


if __name__ == "__main__":
    unittest.main()

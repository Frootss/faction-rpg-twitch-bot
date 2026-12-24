"""Тесты Этапа 2: цикл миссии, приказы, разрешение, !разбор, воспроизводимость."""

from __future__ import annotations

import asyncio
import time
import unittest

from config import Config
from cycle import Phase, MissionCycle
from mission import FactionOrder, generate_mission, resolve_mission
from missions_data import MISSION_TYPES
from models import Faction, FactionState, Message
from storage import SQLiteRepository
from tests.test_stage1 import FakeSender


class TestStage2(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")
        self.config = Config(
            first_mission_minutes=0,
            announce_before_minutes=0,
            order_window_minutes=0,
            resolution_minutes=0,
            result_minutes=0,
            intermission_minutes=0,
        )
        self.sender = FakeSender()
        self.cycle = MissionCycle(self.config, self.repo, self.sender)
        for nick, faction in (("uA", Faction.A), ("uB", Faction.B), ("uC", Faction.C)):
            self.repo.set_player_faction(nick, faction)

    def tearDown(self):
        self.repo.close()

    def test_full_cycle_and_breakdown(self):
        async def flow():
            await self.cycle.tick()  # WAIT → ANNOUNCE
            self.assertEqual(self.cycle.phase, Phase.ANNOUNCE)
            await self.cycle.tick()  # ANNOUNCE → ORDER_WINDOW
            self.assertEqual(self.cycle.phase, Phase.ORDER_WINDOW)
            await self.cycle.handle_command(Message("uA", "!атака"), "атака", ())
            time.sleep(0.01)
            await self.cycle.handle_command(Message("uB", "!оборона"), "оборона", ())
            time.sleep(0.01)
            await self.cycle.handle_command(Message("uC", "!саботаж"), "саботаж", ())
            await self.cycle.tick()  # ORDER_WINDOW → RESOLUTION
            self.assertIsNotNone(self.cycle.mission.result)
            await self.cycle.tick()  # RESOLUTION → RESULT (публикация)
            await self.cycle.tick()  # RESULT → WAIT

        asyncio.run(flow())
        payload = self.repo.last_mission_result()
        self.assertIsNotNone(payload)
        breakdown = MissionCycle.format_breakdown(payload)
        self.assertIn("Разбор миссии", breakdown)
        self.assertIn("База", breakdown)
        self.assertIn("Модификаторы", breakdown)
        self.assertIn("Итог", breakdown)
        self.assertIn("Порог/соперник", breakdown)
        self.assertIn("Вердикт", breakdown)
        self.assertIn("Скрытые модификаторы", breakdown)
        # Анонс + подтверждение приказов + результат
        self.assertEqual(len(self.sender.sent), 3)

    def test_reproducible_generation(self):
        counts = {Faction.A: 3, Faction.B: 3, Faction.C: 3}
        first = generate_mission(self.config, 0, counts)
        second = generate_mission(self.config, 0, counts)
        self.assertEqual(first, second)
        self.assertEqual(len(first[3]), 3)
        keys = [m.conflict_group for m in first[3] if m.conflict_group]
        self.assertLessEqual(len(keys), 1)

    def test_last_order_bonus_and_cooldown(self):
        async def flow():
            await self.cycle.tick()
            await self.cycle.tick()
            await self.cycle.handle_command(Message("uA", "!атака"), "атака", ())
            await self.cycle.handle_command(Message("uA", "!оборона"), "оборона", ())
            self.assertEqual(self.sender.sent[-1], "Слишком рано для смены приказа")
            time.sleep(0.05)
            await self.cycle.handle_command(Message("uB", "!саботаж"), "саботаж", ())
            await self.cycle.tick()

        asyncio.run(flow())
        res = self.cycle.mission.result
        self.assertEqual(res.last_order_faction, Faction.B)
        line_b = next(l for l in res.lines if l.faction == Faction.B)
        self.assertIn("последняя команда +10%", line_b.mods)

    def test_outside_window_and_spend(self):
        async def flow():
            await self.cycle.handle_command(Message("uA", "!атака"), "атака", ())
            self.assertEqual(self.sender.sent[-1], "Окно закрыто")
            await self.cycle.tick()
            await self.cycle.tick()
            # 0 ресурсов → сообщение с кулдауном 60 сек
            await self.cycle.handle_command(Message("uA", "!потратить руду на оборону"), "потратить", ("руду", "на", "оборону"))
            self.assertEqual(self.sender.sent[-1], "Недостаточно ресурсов: руда 0")
            await self.cycle.handle_command(Message("uA", "!потратить руду на оборону"), "потратить", ("руду", "на", "оборону"))
            self.assertEqual(len([s for s in self.sender.sent if "Недостаточно" in s]), 1)
            # Начислим руду и проверим трату + независимость от смены приказа
            state = self.repo.get_faction_state(Faction.A)
            state.resources.ore = 2
            self.repo.update_faction(Faction.A, resources=state.resources)
            await self.cycle.handle_command(Message("uA", "!потратить руду на оборону"), "потратить", ("руду", "на", "оборону"))
            self.assertEqual(self.repo.get_faction_state(Faction.A).resources.ore, 1)
            time.sleep(0.05)
            await self.cycle.handle_command(Message("uA", "!атака"), "атака", ())
            await self.cycle.tick()

        asyncio.run(flow())
        res = self.cycle.mission.result
        line_a = next(l for l in res.lines if l.faction == Faction.A)
        self.assertIn("руда×1 +2 к оборона", line_a.mods)

    def test_breakdown_via_orchestrator(self):
        from orchestrator import Orchestrator

        async def flow():
            orch = Orchestrator(self.config, self.repo, self.sender)
            await orch.cycle.tick()
            await orch.cycle.tick()
            await orch.enqueue(Message("uA", "!атака"))
            task = asyncio.create_task(orch.run())
            await asyncio.sleep(0.03)
            await orch.cycle.tick()  # RESOLUTION
            await orch.cycle.tick()  # RESULT
            await orch.enqueue(Message("uA", "!разбор"))
            await asyncio.sleep(0.03)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        asyncio.run(flow())
        breakdowns = [s for s in self.sender.sent if s.startswith("Разбор миссии")]
        self.assertEqual(len(breakdowns), 1)
        self.assertIn("Скрытые модификаторы:", breakdowns[0])

    def test_threshold_no_status_adjustment(self):
        states = {f: FactionState(f) for f in Faction}
        states[Faction.A].status = "+10%"
        orders = {
            Faction.A: FactionOrder(Faction.A, "attack", participants={"uA"}),
            Faction.B: FactionOrder(Faction.B, "attack", participants={"uB"}),
            Faction.C: FactionOrder(Faction.C, "attack", participants={"uC"}),
        }
        mt = next(m for m in MISSION_TYPES if m.key == "assault")
        res = resolve_mission(
            mission_name="Тест", mtype=mt, mods=[],
            orders=orders, states=states, config=self.config,
        )
        self.assertEqual(res.threshold, 20 + 5 * 3)
        line_a = next(l for l in res.lines if l.faction == Faction.A)
        line_b = next(l for l in res.lines if l.faction == Faction.B)
        self.assertIn("баф +10%", line_a.mods)
        self.assertGreater(line_a.total, line_b.total)


if __name__ == "__main__":
    unittest.main()

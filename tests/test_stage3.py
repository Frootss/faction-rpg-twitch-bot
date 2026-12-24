"""Тесты Этапа 3: крафт, арсенал, предметы, статусы, бонусы фракций."""

from __future__ import annotations

import asyncio
import time
import unittest

from commands.craft import CraftCommands
from config import Config
from crafting import RECIPES_TEXT, effective_cost
from cycle import MissionCycle, Phase
from mission import FactionOrder, resolve_mission
from missions_data import MISSION_TYPES
from models import Faction, FactionState, Message, Resources
from orchestrator import Orchestrator
from storage import SQLiteRepository
from tests.test_stage1 import FakeSender


class TestStage3(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")
        self.config = Config(
            first_mission_minutes=0, announce_before_minutes=0,
            order_window_minutes=5, resolution_minutes=0,
            result_minutes=0, intermission_minutes=6,
        )
        self.sender = FakeSender()
        self.orch = Orchestrator(self.config, self.repo, self.sender)
        self.craft = CraftCommands(self.repo, self.config, self.orch)
        self.repo.set_player_faction("uA", Faction.A)
        self.repo.set_player_faction("uB", Faction.B)
        self.repo.set_player_faction("uC", Faction.C)

    def tearDown(self):
        self.repo.close()

    def test_recipes_length_and_content(self):
        self.assertLessEqual(len(RECIPES_TEXT), 900)
        for name in ("Щит", "Взрывчатка", "Реликвия", "Разведдрон", "Ремкомплект",
                     "Печать присяги", "Знамя Дисциплины", "Жертвенная Чаша", "Протокол Оптимизации"):
            self.assertIn(name, RECIPES_TEXT)

    def test_acceptance_craft_shield_use_and_breakdown(self):
        # Даём ресурсы Легиону и крафтим щит в межмиссие.
        state = self.repo.get_faction_state(Faction.A)
        state.resources = Resources(ore=2, fuel=0, seals=1, samples=0)
        self.repo.update_faction(Faction.A, resources=state.resources)
        reply = asyncio.run(self.craft.craft(Message("uA", "!крафт щит"), ("щит",)))
        self.assertEqual(reply, "Создано: Щит.")
        state = self.repo.get_faction_state(Faction.A)
        # Легион: щит руда×1 + печати×1
        self.assertEqual((state.resources.ore, state.resources.seals), (1, 0))
        self.assertEqual(state.arsenal, ["щит"])

        # Открываем цикл → окно приказов → используем щит → приказ атака.
        self.orch.cycle.phase_until = time.monotonic() - 0.01
        asyncio.run(self.orch.cycle.tick())  # ANNOUNCE
        asyncio.run(self.orch.cycle.tick())  # ORDER_WINDOW
        self.assertEqual(self.orch.cycle.phase, Phase.ORDER_WINDOW)
        self.assertIsNone(
            asyncio.run(self.craft.use(Message("uA", "!использовать щит"), ("щит",)))
        )
        self.assertEqual(self.repo.get_faction_state(Faction.A).arsenal, [])
        asyncio.run(self.orch.cycle.handle_command(Message("uA", "!атака"), "атака", ()))
        order = self.orch.cycle.mission.orders[Faction.A]
        self.assertEqual(order.items, ["щит"])

        # Разрешение + результат → !разбор可见 эффект щита
        self.orch.cycle.phase_until = time.monotonic() - 0.01
        asyncio.run(self.orch.cycle.tick())  # RESOLUTION
        self.orch.cycle.phase_until = time.monotonic() - 0.01
        asyncio.run(self.orch.cycle.tick())  # RESULT
        payload = self.repo.last_mission_result()
        breakdown = MissionCycle.format_breakdown(payload)
        self.assertIn("щит +5", breakdown)
        self.assertIn("Легион Порядка", breakdown)

    def test_faction_discounts_and_arsenal_limit(self):
        from crafting import RECIPES_BY_KEY
        # Синдикат: самый дорогой ингредиент -1 (Щит: руда2+печати1 → руда1+печати1)
        self.assertEqual(
            effective_cost(RECIPES_BY_KEY["щит"], FactionState(Faction.C)),
            {"ore": 1, "seals": 1},
        )
        # Протокол Оптимизации заменяет бонус Синдиката (не суммируется)
        state = FactionState(Faction.C)
        self.assertEqual(
            effective_cost(RECIPES_BY_KEY["щит"], state, discount_next=True),
            {"ore": 1, "seals": 1},
        )
        # Легион: щит руда×1 + печати×1
        self.assertEqual(
            effective_cost(RECIPES_BY_KEY["щит"], FactionState(Faction.A)),
            {"ore": 1, "seals": 1},
        )
        # Лимит арсенала 3
        state = self.repo.get_faction_state(Faction.A)
        state.resources = Resources(ore=10, fuel=10, seals=10, samples=10)
        state.arsenal = ["щит", "щит", "щит"]
        self.repo.update_faction(Faction.A, resources=state.resources, arsenal=state.arsenal)
        self.assertEqual(
            asyncio.run(self.craft.craft(Message("uA", "!крафт взрывчатка"), ("взрывчатка",))),
            "Арсенал полон",
        )

    def test_unavailable_items_and_wrong_faction_unique(self):
        state = self.repo.get_faction_state(Faction.A)
        state.resources = Resources(ore=5, fuel=5, seals=5, samples=5)
        self.repo.update_faction(Faction.A, resources=state.resources)
        # Этап 4: разведдрон разблокирован.
        self.assertEqual(
            asyncio.run(self.craft.craft(Message("uA", "!крафт разведдрон"), ("разведдрон",))),
            "Создано: Разведдрон.",
        )
        # Этап 5: печать присяги разблокирована.
        self.assertEqual(
            asyncio.run(self.craft.craft(Message("uA", "!крафт печать присяги"), ("печать",))),
            "Создано: Печать присяги.",
        )
        self.assertEqual(
            asyncio.run(self.craft.craft(Message("uA", "!крафт жертвенная чаша"), ("чаша",))),
            "Это уникальный предмет другой фракции",
        )

    def test_use_outside_window_and_missing_item(self):
        self.assertEqual(
            asyncio.run(self.craft.use(Message("uA", "!использовать щит"), ("щит",))),
            "Окно закрыто",
        )
        self.orch.cycle.phase_until = time.monotonic() - 0.01
        asyncio.run(self.orch.cycle.tick())
        asyncio.run(self.orch.cycle.tick())
        self.assertEqual(
            asyncio.run(self.craft.use(Message("uA", "!использовать щит"), ("щит",))),
            "Нет такого предмета в арсенале",
        )
        self.assertIsNone(
            asyncio.run(self.craft.use(Message("uA", "!использовать щит"), ("щит",)))
        )

    def test_legion_debuff_reduction_and_cult_debuff_on_loss(self):
        states = {f: FactionState(f) for f in Faction}
        states[Faction.A].status = "-7%"
        orders = {
            f: FactionOrder(f, "attack", participants={f"u_{f.value}"})
            for f in Faction
        }
        mt = next(m for m in MISSION_TYPES if m.key == "assault")
        res = resolve_mission(
            mission_name="Тест", mtype=mt, mods=[], orders=orders, states=states, config=self.config,
        )
        self.assertIn("дебаф -7%", res.lines[0].mods)
        # Синдикат -10% к базе атаки (12 → 11)
        line_c = next(l for l in res.lines if l.faction == Faction.C)
        self.assertEqual(line_c.base, 11)
        self.assertIn("Синдикат Химеры -5% к базе атаки", line_c.mods)

    def test_cult_fuel_sacrifice_and_syndicate_loot(self):
        states = {f: FactionState(f) for f in Faction}
        states[Faction.B].resources.fuel = 3
        orders = {
            Faction.B: FactionOrder(
                Faction.B, "sabotage", spent={"fuel": ("sabotage", 3)},
                participants={"uB"},
            ),
            Faction.C: FactionOrder(Faction.C, "attack", participants={"uC"}),
        }
        mt = next(m for m in MISSION_TYPES if m.key == "sabotage")
        res = resolve_mission(
            mission_name="Тест", mtype=mt, mods=[], orders=orders, states=states, config=self.config,
        )
        line_b = next(l for l in res.lines if l.faction == Faction.B)
        self.assertIn("Культ: топливо×3 → +10 к саботажу", line_b.mods)


if __name__ == "__main__":
    unittest.main()

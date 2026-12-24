"""Правки после живой проверки Этапа 2 (10 замечаний)."""

from __future__ import annotations

import asyncio
import time
import unittest

from config import Config
from cycle import MissionCycle
from missions_data import LOCATIONS
from models import Faction, Message
from parser import CommandParser, parse_faction
from storage import SQLiteRepository
from tests.test_stage1 import FakeSender
from text_utils import plural_minutes, plural_participants, plural_points, plural_wins


class TestFixes(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")
        self.config = Config(
            first_mission_minutes=0,
            announce_before_minutes=0,
            order_window_minutes=5,
            resolution_minutes=0,
            result_minutes=0,
            intermission_minutes=6,
        )
        self.sender = FakeSender()
        self.cycle = MissionCycle(self.config, self.repo, self.sender)

    def tearDown(self):
        self.repo.close()

    def test_1_pluralization(self):
        self.assertEqual(plural_minutes(0), "0 минут")
        self.assertEqual(plural_minutes(1), "1 минута")
        self.assertEqual(plural_minutes(2), "2 минуты")
        self.assertEqual(plural_minutes(5), "5 минут")
        self.assertEqual(plural_minutes(21), "21 минута")
        self.assertEqual(plural_participants(1), "1 участник")
        self.assertEqual(plural_participants(3), "3 участника")
        self.assertEqual(plural_participants(0), "0 участников")
        self.assertEqual(plural_points(1), "1 очко")
        self.assertEqual(plural_points(3), "3 очка")
        self.assertEqual(plural_points(5), "5 очков")
        self.assertEqual(plural_wins(0), "0 побед")
        self.assertEqual(plural_wins(1), "1 победа")
        self.assertEqual(plural_wins(2), "2 победы")

    def test_2_3_config_and_announce_timing(self):
        real = Config()
        self.assertEqual(real.order_window_minutes, 5)
        self.assertEqual(real.announce_before_minutes, 2)
        self.assertEqual(real.first_mission_minutes, 10)
        self.assertEqual(real.intermission_minutes, 6)
        self.assertEqual(real.resolution_minutes, 20)
        self.assertEqual(real.result_minutes, 5)

        cfg2 = Config(first_mission_minutes=10, announce_before_minutes=2, order_window_minutes=5)
        cycle2 = MissionCycle(cfg2, self.repo, self.sender)
        cycle2.phase_until = time.monotonic() - 0.01
        asyncio.run(cycle2.tick())
        announce = self.sender.sent[-1]
        self.assertIn("через 2 минуты", announce)
        self.assertIn("Окно приказов — 5 минут", announce)

    def test_4_order_confirmation_batched_per_faction(self):
        for nick, faction in (("uA1", Faction.A), ("uA2", Faction.A), ("uB", Faction.B)):
            self.repo.set_player_faction(nick, faction)
        self.cycle.phase_until = time.monotonic() - 0.01
        asyncio.run(self.cycle.tick())  # ANNOUNCE
        asyncio.run(self.cycle.tick())  # ORDER_WINDOW
        async def flow():
            await self.cycle.handle_command(Message("uA1", "!атака"), "атака", ())
            await self.cycle.handle_command(Message("uA2", "!оборона"), "оборона", ())
            await self.cycle.handle_command(Message("uB", "!саботаж"), "саботаж", ())
            self.cycle.mission.last_confirm_sent_at = 0.0
            await self.cycle.tick()
        asyncio.run(flow())
        batch = self.sender.sent[-1]
        self.assertIn("Легион Порядка: приказ — атака. Зафиксировано.", batch)
        self.assertIn("Культ Пепла: приказ — саботаж. Зафиксировано.", batch)
        self.assertEqual(batch.count("Легион Порядка:"), 1)
        self.assertEqual(batch.count("Культ Пепла:"), 1)

    def test_5_7_summary_has_impact_key_factor_buff_line(self):
        for nick, faction in (("uA1", Faction.A), ("uA2", Faction.A), ("uA3", Faction.A), ("uB", Faction.B)):
            self.repo.set_player_faction(nick, faction)
        self.cycle.phase_until = time.monotonic() - 0.01
        async def flow():
            await self.cycle.tick()  # ANNOUNCE
            await self.cycle.tick()  # ORDER_WINDOW
            await self.cycle.handle_command(Message("uA1", "!атака"), "атака", ())
            await self.cycle.handle_command(Message("uA2", "!атака"), "атака", ())
            await self.cycle.handle_command(Message("uB", "!оборона"), "оборона", ())
            self.cycle.phase_until = time.monotonic() - 0.01
            await self.cycle.tick()  # RESOLUTION
            self.cycle.phase_until = time.monotonic() - 0.01
            await self.cycle.tick()  # RESULT
            self.cycle.phase_until = time.monotonic() - 0.01
            await self.cycle.tick()  # RESULT → WAIT
        asyncio.run(flow())
        summary = self.sender.sent[-1]
        self.assertIn("Импакт:", summary)
        self.assertIn("(1 участник)", summary)
        self.assertIn("(0)", summary)
        # VERDICT + IMPACT + KEY_FACTOR + BUFF/DEBUFF_LINE
        self.assertGreaterEqual(sum(len(s.strip()) for s in summary.split(".")), 4)
        self.assertTrue(any(k in summary for k in (
            "Следующая миссия:", "Тень ложится на отряд:", "Долг оплачен:",
            "Штабы готовятся:", "На грядущий бой:",
        )))
        self.assertTrue(any(k in summary for k in (
            "Щит выдержал удар.", "Взрывчатка пробила брешь.", "Разведка не подвела.",
            "Последняя команда решила исход.", "Топливо сгорело не зря.",
            "Реликвия заглушила проклятие.", "Не хватило", "Ресурсы кончились",
            "Соперник переиграл вас.", "Последняя команда не спасла.", "Тьма оказалась сильнее.",
        )))

    def test_8_location_prepositional_and_genitive_forms(self):
        from missions_data import MISSION_TYPES
        self.assertEqual(len(LOCATIONS), 12)
        for nom, loc, gen in LOCATIONS:
            if nom == "Гниль изнутри":
                self.assertEqual((nom, loc, gen), ("Гниль изнутри", "Гнили изнутри", "Гнили изнутри"))
            else:
                self.assertEqual(len({nom, loc, gen}), 3)
        self.assertIn(("Последний Вздох", "Последнем Вздохе", "Последнего Вздоха"), LOCATIONS)
        self.assertIn(("Пепельная Тропа", "Пепельной Тропе", "Пепельной Тропы"), LOCATIONS)
        self.assertIn(("Кровавая Переправа", "Кровавой Переправе", "Кровавой Переправы"), LOCATIONS)
        defense = next(m for m in MISSION_TYPES if m.key == "defense")
        self.assertEqual(
            defense.flavor.format(LOCATION_GEN="Кровавой Переправы"),
            "Врата Кровавой Переправы под осадой. Держитесь.",
        )

    def test_9_no_emoji_in_welcome(self):
        import templates
        welcome = templates.welcome(10)
        self.assertTrue(all(ord(c) < 0x1F000 for c in welcome))
        self.assertIn("(!вступить B, саботаж)", welcome)

    def test_10_cyrillic_faction_aliases_and_normalization(self):
        parse = CommandParser()
        self.assertEqual(parse_faction("A"), Faction.A)
        self.assertEqual(parse_faction("а"), Faction.A)  # кириллическая а
        self.assertEqual(parse_faction("А"), Faction.A)
        self.assertEqual(parse_faction("легион"), Faction.A)
        self.assertEqual(parse_faction("ЛЕГИОН"), Faction.A)
        self.assertEqual(parse_faction("Легион"), Faction.A)
        self.assertEqual(parse_faction("порядок"), Faction.A)
        self.assertEqual(parse_faction("в"), Faction.B)  # кириллическая в
        self.assertEqual(parse_faction("культ"), Faction.B)
        self.assertEqual(parse_faction("пепел"), Faction.B)
        self.assertEqual(parse_faction("с"), Faction.C)  # кириллическая с
        self.assertEqual(parse_faction("синдикат"), Faction.C)
        self.assertEqual(parse_faction("шестерни"), Faction.C)
        self.assertEqual(parse_faction("D"), Faction.D)
        self.assertEqual(parse.parse("!вступить ЛЕГИОН").args, ("легион",))

        from commands.join import JoinCommand
        join = JoinCommand(self.repo)
        for variant in ("A", "а", "легион", "ЛЕГИОН", "Легион", "порядок"):
            nick = "u_" + str(abs(hash(variant)))
            asyncio.run(join.handle(Message(nick, f"!вступить {variant}"), (variant,)))
            self.assertEqual(self.repo.get_player(nick).faction, Faction.A, variant)


if __name__ == "__main__":
    unittest.main()

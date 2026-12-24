"""Тесты Этапа 1: парсинг, состояние, команды, стоп-кран, тишина."""

from __future__ import annotations

import asyncio
import time
import unittest

from commands.join import JoinCommand
from commands.status import StatusCommand
from commands.stop import StopCommand, is_moderator
from config import Config
from irc import parse_irc_line, parse_tags
from models import Faction, Message
from orchestrator import Orchestrator
from parser import CommandParser, parse_faction
from storage import SQLiteRepository
import templates


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)


class TestParser(unittest.TestCase):
    def test_parse_command_and_aliases(self):
        p = CommandParser()
        self.assertEqual(p.parse("!вступить A").name, "вступить")
        self.assertEqual(p.parse("!ВСТУПИТЬ Легион").args, ("легион",))
        self.assertIsNone(p.parse("привет"))
        self.assertIsNone(p.parse("!"))
        self.assertEqual(parse_faction("A"), Faction.A)
        self.assertEqual(parse_faction("легион"), Faction.A)
        self.assertEqual(parse_faction("культ"), Faction.B)
        self.assertEqual(parse_faction("синдикат"), Faction.C)
        self.assertEqual(parse_faction("D"), Faction.D)

    def test_irc_tags_and_line(self):
        self.assertEqual(parse_tags("@badges=broadcaster/1;mod=0"), {"badges": "broadcaster/1", "mod": "0"})
        parsed = parse_irc_line(
            "@badges=moderator/1,subscriber/3;display-name=Mod :mod!mod@mod.tmi.twitch.tv PRIVMSG #chan :!стоп"
        )
        self.assertEqual(parsed["command"], "PRIVMSG")
        self.assertEqual(parsed["prefix"], "mod!mod@mod.tmi.twitch.tv")
        self.assertEqual(parsed["prefix"].split("!", 1)[0], "mod")
        self.assertEqual(parsed["trailing"], "!стоп")
        self.assertEqual(parsed["tags"]["badges"], "moderator/1,subscriber/3")


class TestAcceptance(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")
        self.config = Config(moderators=frozenset({"configmod"}))
        self.sender = FakeSender()
        self.orch = Orchestrator(self.config, self.repo, self.sender)
        self.join = JoinCommand(self.repo)
        self.status = StatusCommand(self.repo)

    def tearDown(self):
        self.repo.close()

    def test_join_and_status_zero_resources(self):
        viewer = Message(nick="viewer", text="!вступить A")
        reply = asyncio.run(self.join.handle(viewer, ("A",)))
        self.assertEqual(reply, "viewer, присяга принята: Легион Порядка. !статус — твои ресурсы.")
        self.assertEqual(self.repo.get_player("viewer").faction, Faction.A)
        status = asyncio.run(self.status.handle(Message(nick="viewer", text="!статус"), ()))
        self.assertEqual(
            status,
            "Титул: Новичок. Ур. 1 (XP: 0). " "Легион Порядка. Ресурсы: руда 0, топливо 0, печати 0, образцы 0. "
            "Арсенал: пусто. Статус: нет. Разведзапас: 0. "
            "Импакт за стрим: 0%. Репутация: 0 побед.",
        )

    def test_status_without_faction(self):
        status = asyncio.run(self.status.handle(Message(nick="newbie", text="!статус"), ()))
        self.assertEqual(status, templates.STATUS_NO_FACTION)

    def test_join_alias_and_no_faction_change(self):
        viewer = Message(nick="viewer", text="!вступить легион")
        asyncio.run(self.join.handle(viewer, ("легион",)))
        # Повторное вступление даёт ровно один ответ, фракция не меняется.
        repeat = asyncio.run(self.join.handle(Message(nick="viewer", text="!вступить B"), ("B",)))
        self.assertEqual(repeat, "Ты уже присягнул: Легион Порядка. Смена — !сменить (позже).")
        self.assertEqual(self.repo.get_player("viewer").faction, Faction.A)
        # Следующие повторные ответы подавлены 60 сек.
        self.assertIsNone(
            asyncio.run(self.join.handle(Message(nick="viewer", text="!вступить C"), ("C",)))
        )

    def test_moderator_rights(self):
        self.assertTrue(is_moderator(Message("broad", "", {"badges": "broadcaster/1"}), self.config))
        self.assertTrue(is_moderator(Message("mod", "", {"badges": "moderator/1"}), self.config))
        self.assertTrue(is_moderator(Message("configmod", ""), self.config))
        self.assertFalse(is_moderator(Message("viewer", ""), self.config))

    def test_stop_silences_and_start_resumes(self):
        mod = Message("mod", "!стоп", {"badges": "moderator/1"})
        stop = StopCommand(self.repo, self.config, self.orch)
        asyncio.run(stop.handle(mod, (), stop=True))
        self.assertTrue(self.orch.stopped)
        self.assertTrue(self.repo.is_stopped())
        asyncio.run(self.orch.welcome())
        asyncio.run(self.orch.check_idle())
        self.assertEqual(self.sender.sent, [])

        asyncio.run(stop.handle(mod, (), stop=False))
        self.assertFalse(self.orch.stopped)
        self.assertFalse(self.repo.is_stopped())
        asyncio.run(self.orch.welcome())
        self.assertEqual(len(self.sender.sent), 1)

    def test_non_moderator_cannot_stop(self):
        stop = StopCommand(self.repo, self.config, self.orch)
        asyncio.run(stop.handle(Message("viewer", "!стоп"), (), stop=True))
        self.assertFalse(self.orch.stopped)

    def test_idle_reminders_limits(self):
        cfg = Config(idle_first_minutes=0, idle_next_minutes=0, idle_max_count=3)
        orch = Orchestrator(cfg, self.repo, self.sender)
        time.sleep(0.01)
        asyncio.run(orch.check_idle())
        self.assertEqual(len(self.sender.sent), 1)
        time.sleep(0.01)
        orch._last_outgoing_at = -999.0
        asyncio.run(orch.check_idle())
        orch._last_outgoing_at = -999.0
        asyncio.run(orch.check_idle())
        orch._last_outgoing_at = -999.0
        asyncio.run(orch.check_idle())
        self.assertEqual(len(self.sender.sent), 3)

    def test_welcome_uses_first_mission_minutes(self):
        asyncio.run(self.orch.welcome())
        self.assertIn("Первая миссия — через 10 минут.", self.sender.sent[0])
        self.assertIn("Присяга не бесплатна.", self.sender.sent[0])

    def test_full_orchestrator_flow(self):
        async def flow():
            task = asyncio.create_task(self.orch.run())
            await self.orch.enqueue(Message("viewer", "!вступить A"))
            await asyncio.sleep(0.05)
            await self.orch.enqueue(Message("viewer", "!статус"))
            await asyncio.sleep(0.05)
            await self.orch.enqueue(Message("mod", "!стоп", {"badges": "moderator/1"}))
            await asyncio.sleep(0.05)
            await self.orch.enqueue(Message("viewer2", "!вступить B"))
            await asyncio.sleep(0.05)
            await self.orch.enqueue(Message("mod", "!старт", {"badges": "moderator/1"}))
            await asyncio.sleep(0.05)
            # Второй join после паузы > 30с окна батча
            self.orch._last_batch_at = 0.0
            self.orch._last_outgoing_at = -999.0
            await self.orch.enqueue(Message("viewer2", "!вступить B"))
            await asyncio.sleep(0.05)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        asyncio.run(flow())
        self.assertTrue(any("Присягнул: viewer → Легион Порядка." in s for s in self.sender.sent), self.sender.sent)
        self.assertTrue(any("Легион Порядка. Ресурсы:" in s for s in self.sender.sent), self.sender.sent)
        self.assertTrue(any("Присягнул: viewer2 → Культ Пепла." in s for s in self.sender.sent), self.sender.sent)
        self.assertEqual(self.repo.get_player("viewer2").faction, Faction.B)
        self.assertFalse(self.orch.stopped)

if __name__ == "__main__":
    unittest.main()

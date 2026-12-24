import unittest

from config import Config
from models import compute_level, compute_title, role_xp_multiplier
from spam import score_message
from storage import SQLiteRepository


class TitleLevelTests(unittest.TestCase):
    def test_compute_level(self):
        self.assertEqual(compute_level(0), 1)
        self.assertEqual(compute_level(499), 1)
        self.assertEqual(compute_level(500), 2)
        self.assertEqual(compute_level(5500), 12)

    def test_compute_title_thresholds(self):
        self.assertEqual(compute_title(0, 0, 0), "\u041d\u043e\u0432\u0438\u0447\u043e\u043a")
        self.assertEqual(compute_title(10, 0, 0), "\u0412\u0435\u0442\u0435\u0440\u0430\u043d")
        self.assertEqual(compute_title(9, 99, 99), "\u041d\u043e\u0432\u0438\u0447\u043e\u043a")
        self.assertEqual(compute_title(50, 5, 0), "\u041b\u0435\u0433\u0438\u043e\u043d\u0435\u0440")
        self.assertEqual(compute_title(50, 4, 99), "\u0412\u0435\u0442\u0435\u0440\u0430\u043d")
        self.assertEqual(compute_title(100, 10, 3), "\u041b\u0435\u0433\u0435\u043d\u0434\u0430")
        self.assertEqual(compute_title(100, 10, 2), "\u041b\u0435\u0433\u0438\u043e\u043d\u0435\u0440")

    def test_role_multiplier(self):
        self.assertEqual(role_xp_multiplier({}), 1.0)
        self.assertEqual(role_xp_multiplier({"badges": "subscriber/1"}), 1.2)
        self.assertEqual(role_xp_multiplier({"badges": "founder/0"}), 1.2)
        self.assertEqual(role_xp_multiplier({"badges": "vip/1"}), 1.3)
        self.assertEqual(role_xp_multiplier({"badges": "moderator/1"}), 1.4)
        self.assertEqual(role_xp_multiplier({"badges": "broadcaster/1"}), 1.4)
        self.assertEqual(role_xp_multiplier({"badges": "subscriber/1,vip/1,moderator/1"}), 1.9)


class SpamTests(unittest.TestCase):
    def test_link(self):
        r = score_message("see http://x.com", is_duplicate=False, cfg=Config())
        self.assertIn("link", r.reasons)
        self.assertGreaterEqual(r.score, 2)

    def test_mention(self):
        r = score_message("hi @someone", is_duplicate=False, cfg=Config())
        self.assertIn("mention", r.reasons)

    def test_duplicate_blocks(self):
        r = score_message("hello", is_duplicate=True, cfg=Config())
        self.assertIn("duplicate", r.reasons)
        self.assertTrue(r.blocked)

    def test_caps(self):
        r = score_message("THIS IS VERY LOUD MESSAGE", is_duplicate=False, cfg=Config())
        self.assertIn("caps", r.reasons)

    def test_emoji_spam(self):
        r = score_message("hi 😀😃😄😁😆😅", is_duplicate=False, cfg=Config())
        self.assertIn("emoji", r.reasons)

    def test_wall(self):
        r = score_message("x" * 250, is_duplicate=False, cfg=Config())
        self.assertIn("wall", r.reasons)

    def test_repeat_chars(self):
        r = score_message("loooooool", is_duplicate=False, cfg=Config())
        self.assertIn("repeat_chars", r.reasons)

    def test_presets_thresholds(self):
        soft = Config(spam_preset="soft", spam_score_threshold=4)
        medium = Config(spam_preset="medium", spam_score_threshold=3)
        hard = Config(spam_preset="hard", spam_score_threshold=2)
        msg = "hello"
        self.assertFalse(score_message(msg, is_duplicate=False, cfg=soft).blocked)
        self.assertFalse(score_message(msg, is_duplicate=False, cfg=medium).blocked)
        self.assertFalse(score_message(msg, is_duplicate=False, cfg=hard).blocked)
        dup = "hello"
        self.assertFalse(score_message(dup, is_duplicate=True, cfg=soft).blocked)  # 3 < 4
        self.assertTrue(score_message(dup, is_duplicate=True, cfg=medium).blocked)  # 3 >= 3
        self.assertTrue(score_message(dup, is_duplicate=True, cfg=hard).blocked)


class StorageXpTests(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(":memory:")

    def tearDown(self):
        self.repo.close()

    def test_award_xp_clamps_stream_cap(self):
        self.repo.ensure_player("u1", now=0.0)
        got = self.repo.award_xp("u1", 195, now=1.0, stream_cap=200, kind="generic")
        self.assertEqual(got, 195)
        got2 = self.repo.award_xp("u1", 20, now=2.0, stream_cap=200, kind="first_message")
        self.assertEqual(got2, 5)
        p = self.repo.get_player("u1")
        self.assertEqual(p.xp, 200)
        self.assertEqual(p.xp_this_stream, 200)

    def test_message_cooldown_and_hour_cap(self):
        self.repo.ensure_player("u1", now=0.0)
        got = self.repo.award_xp("u1", 4, now=100.0, stream_cap=200, hour_cap=8, message_cooldown_sec=90, kind="message")
        self.assertEqual(got, 4)
        got2 = self.repo.award_xp("u1", 4, now=120.0, stream_cap=200, hour_cap=8, message_cooldown_sec=90, kind="message")
        self.assertEqual(got2, 0)  # cooldown
        got3 = self.repo.award_xp("u1", 4, now=200.0, stream_cap=200, hour_cap=8, message_cooldown_sec=90, kind="message")
        self.assertEqual(got3, 4)
        got4 = self.repo.award_xp("u1", 4, now=300.0, stream_cap=200, hour_cap=8, message_cooldown_sec=90, kind="message")
        self.assertEqual(got4, 0)  # hour cap reached (8)

    def test_record_counters(self):
        self.repo.ensure_player("u1", now=0.0)
        self.repo.record_participation("u1")
        self.repo.record_win("u1")
        self.repo.record_intel("u1")
        p = self.repo.get_player("u1")
        self.assertEqual(p.missions_participated, 1)
        self.assertEqual(p.missions_won, 1)
        self.assertEqual(p.intel_used, 1)

    def test_last_xp_multiplier_saved(self):
        self.repo.ensure_player("u1", now=0.0)
        self.repo.set_last_xp_multiplier("u1", 1.4)
        self.assertEqual(self.repo.get_last_xp_multiplier("u1"), 1.4)
        self.assertEqual(self.repo.get_last_xp_multiplier("missing"), 1.0)

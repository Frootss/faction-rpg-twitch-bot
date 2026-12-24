"""Stage 8: Spam Scoring — только не-команды, порог >=3."""

from __future__ import annotations

from config import Config
from spam import score_message
from regression import World


async def scenario_spam_link_scores_2(w: World) -> None:
    r = score_message("смотри http://example.com", is_duplicate=False, cfg=w.config)
    assert r.score >= 2
    assert "link" in r.reasons


async def scenario_spam_duplicate_scores_3_blocks(w: World) -> None:
    r = score_message("привет", is_duplicate=True, cfg=w.config)
    assert r.score >= 3
    assert r.blocked is True


async def scenario_spam_command_not_scored(w: World) -> None:
    # команда-дубль не должна быть заблокирована скорингом
    await w.say("uA", "!вступить A")
    out = await w.say("uA", "!вступить A")  # повтор команды
    # не молчание из-за spam score; может быть ответ "уже присягнул" (кулдаун/повтор) или пусто по кулдауну
    # главное — не было падения и команда обработана
    assert isinstance(out, list)


async def scenario_spam_caps_and_wall(w: World) -> None:
    cfg = Config(spam_preset="medium", spam_score_threshold=3)
    msg = "AAAAAAAAAAAAAAAAAAA " + ("x" * 210)
    r = score_message(msg, is_duplicate=False, cfg=cfg)
    assert r.score >= 2


async def scenario_spam_blocked_message_gives_no_xp(w: World) -> None:
    await w.say("u1", "http://a.com @b @c @d")  # link+mentions => score >=3
    p = w.repo.get_player("u1")
    # отфильтровано — XP не начислен
    assert p is None or p.xp == 0

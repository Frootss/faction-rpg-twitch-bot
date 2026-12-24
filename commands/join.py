"""!вступить — фиксация фракции зрителя."""

from __future__ import annotations

import logging
import time

from models import FACTION_NAMES, Faction, Message
from parser import parse_faction
from storage import Repository
import templates

log = logging.getLogger(__name__)

JOIN_SUCCESS_COOLDOWN = 10.0
JOIN_REPEAT_COOLDOWN = 60.0


class JoinCommand:
    def __init__(self, repo: Repository, config=None) -> None:
        self.repo = repo
        self.config = config
        self._last_join: dict[str, float] = {}
        self._last_repeat_reply: dict[str, float] = {}

    async def handle(self, msg: Message, args: tuple[str, ...]) -> str | None:
        nick = msg.nick.lower()
        now = time.monotonic()
        existing = self.repo.get_player(nick)
        if existing is not None and existing.faction is not None:
            last_reply = self._last_repeat_reply.get(nick)
            if last_reply is not None and now - last_reply < JOIN_REPEAT_COOLDOWN:
                return None
            self._last_repeat_reply[nick] = now
            return templates.JOIN_ALREADY.format(faction=FACTION_NAMES[existing.faction])

        faction: Faction | None = parse_faction(args[0] if args else None)
        if faction is None:
            return None

        last_join = self._last_join.get(nick)
        if last_join is not None and now - last_join < float(getattr(self.config, 'join_cooldown_sec', JOIN_SUCCESS_COOLDOWN)):
            return None

        self.repo.set_player_faction(nick, faction)
        self._last_join[nick] = now
        log.info("Игрок %s вступил в фракцию %s", nick, faction.value)
        return templates.JOIN_ACCEPTED.format(
            nick=msg.nick, faction=FACTION_NAMES[faction]
        )

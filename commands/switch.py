"""!сменить (Этап 5) и !выдать_право (ручной режим 5.0)."""

from __future__ import annotations

import logging
import time

from config import Config
from cycle import Phase
from models import FACTION_NAMES, Faction, Message
from parser import parse_faction
from storage import Repository

log = logging.getLogger(__name__)

SWITCH_COOLDOWN = 60.0
RIGHT_TTL_SECONDS = 5 * 60.0


class SwitchCommands:
    def __init__(self, repo: Repository, config: Config, orchestrator: object) -> None:
        self.repo = repo
        self.config = config
        self.orchestrator = orchestrator
        self._cooldowns: dict[str, float] = {}

    def _cooldown_ok(self, nick: str) -> bool:
        now = time.monotonic()
        last = self._cooldowns.get(nick, 0.0)
        cd = float(getattr(self.config, 'switch_cooldown_sec', SWITCH_COOLDOWN))
        if now - last < cd:
            return False
        self._cooldowns[nick] = now
        return True

    async def grant_right(self, msg: Message, args: tuple[str, ...]) -> str | None:
        # Модератор вручную выдаёт право (режим 5.0 без EventSub).
        from commands.stop import is_moderator

        if not is_moderator(msg, self.config):
            return None
        if not args:
            return None
        target = args[0].lstrip("@").lower()
        until = time.time() + RIGHT_TTL_SECONDS
        # Убедимся, что игрок существует в БД (право может быть выдано до !вступить? нет).
        player = self.repo.get_player(target)
        if player is None:
            self.repo.grant_switch_right(target, until)
        else:
            self.repo.grant_switch_right(target, until)
        log.info("Право на смену выдано %s модератором %s", target, msg.nick)
        return f"Право на смену выдано: {target} (5 минут)."

    async def switch(self, msg: Message, args: tuple[str, ...]) -> str | None:
        nick = msg.nick.lower()
        player = self.repo.get_player(nick)
        if player is None or player.faction is None:
            if not self._cooldown_ok(nick):
                return None
            return "Ты ещё не присягнул. !вступить A/B/C/D"

        has_switched, right_until = self.repo.get_switch_state(nick)
        if has_switched:
            if not self._cooldown_ok(nick):
                return None
            return "Смена возможна только один раз"

        if self.orch_phase() != Phase.WAIT:
            if not self._cooldown_ok(nick):
                return None
            return "Смена только в межмиссие"

        target = parse_faction(args[0] if args else None)
        if target is None or target == player.faction:
            return None

        now = time.time()
        if right_until is None or right_until < now:
            if not self._cooldown_ok(nick):
                return None
            return "Нет права на смену. Требуется 2500 Channel Points"

        # Штраф: фиксированный -2/-2/-2 от казны фракции-источника (кламп до 0).
        # Печать присяги: -20% к штрафу (floor(2*0.8)=1), расходуется.
        state = self.repo.get_faction_state(player.faction)
        has_seal = "печать присяги" in state.arsenal
        penalty = 1 if has_seal else 2
        state.resources.ore = max(0, state.resources.ore - penalty)
        state.resources.fuel = max(0, state.resources.fuel - penalty)
        state.resources.seals = max(0, state.resources.seals - penalty)
        if has_seal:
            state.arsenal.remove("печать присяги")
        self.repo.update_faction(player.faction, resources=state.resources, arsenal=state.arsenal)

        old_faction = player.faction
        self.repo.set_player_faction(nick, target)
        self.repo.consume_switch_right(nick)
        log.info("Смена фракции %s: %s -> %s (штраф %d)", nick, old_faction.value, target.value, penalty)
        return (
            f"{msg.nick} отрёкся от {FACTION_NAMES[old_faction]}. "
            f"{FACTION_NAMES[target]} принял его. Присяга не бесплатна."
        )

    def orch_phase(self) -> Phase:
        return self.orchestrator.cycle.phase

"""!рецепты, !крафт, !использовать (Этап 3)."""

from __future__ import annotations

import logging
import time

from config import Config
from crafting import (
    ARSENAL_LIMIT,
    RECIPES_BY_KEY,
    RECIPES_TEXT,
    craft,
    normalize_item_arg,
)
from cycle import Phase
from models import Message
from storage import Repository

log = logging.getLogger(__name__)


class CraftCommands:
    def __init__(self, repo: Repository, config: Config, orchestrator: object) -> None:
        self.repo = repo
        self.config = config
        self.orchestrator = orchestrator
        self._missing_item_notices: dict[str, float] = {}

    async def recipes(self, msg: Message, args: tuple[str, ...]) -> str:
        return RECIPES_TEXT

    async def craft(self, msg: Message, args: tuple[str, ...]) -> str | None:
        if self.orchestrator.cycle.phase != Phase.WAIT:
            return "Крафт только в межмиссие"
        player = self.repo.get_player(msg.nick)
        if player is None or player.faction is None:
            return "Ты ещё не присягнул. !вступить A/B/C/D"
        key = normalize_item_arg(args)
        recipe = RECIPES_BY_KEY.get(key)
        if recipe is None:
            return None
        state = self.repo.get_faction_state(player.faction)
        discount_next = "протокол-крафт" in (state.status or "")
        reply, ok = craft(
            recipe,
            state,
            discount_next=discount_next,
            arsenal_limit=int(getattr(self.config, "arsenal_limit", ARSENAL_LIMIT)),
        )
        if not ok:
            return reply
        new_status = None if discount_next else state.status
        self.repo.update_faction(
            player.faction,
            resources=state.resources,
            arsenal=state.arsenal,
            status=new_status,
        )
        log.info("Крафт %s фракцией %s", recipe.key, player.faction.value)
        return reply

    async def use(self, msg: Message, args: tuple[str, ...]) -> str | None:
        if self.orchestrator.cycle.phase != Phase.ORDER_WINDOW:
            return "Окно закрыто"
        player = self.repo.get_player(msg.nick)
        if player is None or player.faction is None:
            return "Ты ещё не присягнул. !вступить A/B/C/D"
        key = normalize_item_arg(args)
        if key not in RECIPES_BY_KEY:
            return None
        state = self.repo.get_faction_state(player.faction)
        if key not in state.arsenal:
            now = time.monotonic()
            nick = msg.nick.lower()
            if now - self._missing_item_notices.get(nick, 0.0) < 60.0:
                return None
            self._missing_item_notices[nick] = now
            return "Нет такого предмета в арсенале"
        if key == "разведдрон":
            return "Разведдрон сработает автоматически при !разведка"
        if key == "печать присяги":
            return "Печать присяги сработает автоматически при !сменить"

        state.arsenal.remove(key)
        self.repo.update_faction(player.faction, arsenal=state.arsenal)
        mission = self.orchestrator.cycle.mission
        if mission is not None:
            order = mission.orders.get(player.faction)
            if order is None:
                from mission import FactionOrder
                mission.global_order_counter += 1
                order = FactionOrder(
                    faction=player.faction,
                    order_type="defense" if key in ("щит", "ремкомплект", "знамя дисциплины") else "attack",
                    order_at=time.monotonic(),
                    order_global_at=mission.global_order_counter,
                    participants={msg.nick.lower()},
                )
                mission.orders[player.faction] = order
            order.items.append(key)
            self.orchestrator.cycle._queue_confirmation(
                player.faction, f"применён предмет: {RECIPES_BY_KEY[key].label}"
            )
        log.info("Предмет %s использован фракцией %s", key, player.faction.value)
        return None

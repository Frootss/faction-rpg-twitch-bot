"""!статус — ресурсы, арсенал, статус, разведзапас, импакт, титул, XP.""" 

from __future__ import annotations

from models import Message, compute_level, compute_title
from storage import Repository
import templates


class StatusCommand:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    async def handle(self, msg: Message, args: tuple[str, ...]) -> str | None:
        player = self.repo.get_player(msg.nick)
        if player is None or player.faction is None:
            return templates.STATUS_NO_FACTION
        faction = self.repo.get_faction_state(player.faction).format_status()
        title = compute_title(player.missions_participated, player.missions_won, player.intel_used)
        level = compute_level(player.xp)
        return f"Титул: {title}. Ур. {level} (XP: {player.xp}). {faction}"

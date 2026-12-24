"""!стоп / !старт — мгновенное молчание бота и его снятие для модераторов."""

from __future__ import annotations

import logging

from config import Config
from models import Message
from storage import Repository

log = logging.getLogger(__name__)


def is_moderator(msg: Message, config: Config) -> bool:
    return msg.is_moderator or msg.nick.lower() in config.moderators


class StopCommand:
    def __init__(self, repo: Repository, config: Config, orchestrator: object) -> None:
        self.repo = repo
        self.config = config
        self.orchestrator = orchestrator

    async def handle(self, msg: Message, args: tuple[str, ...], *, stop: bool) -> None:
        if not is_moderator(msg, self.config):
            return
        self.repo.set_stopped(stop)
        self.orchestrator.set_stopped(stop)
        log.info(
            "Модератор %s:%s (флаг в памяти + БД)",
            msg.nick, "!стоп" if stop else "!старт",
        )

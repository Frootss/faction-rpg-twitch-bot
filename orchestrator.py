"""Оркестратор: очередь сообщений, диспетчер команд, стоп-кран, антиспам (Этап 6/8)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from dataclasses import replace
from typing import Any, Awaitable, Callable

from commands.craft import CraftCommands
from commands.join import JoinCommand
from commands.status import StatusCommand
from commands.stop import StopCommand
from commands.switch import SwitchCommands
from config import Config
from cycle import MissionCycle
from models import FACTION_NAMES, Faction, Message, compute_level, compute_title, role_xp_multiplier
from parser import CommandParser, is_known
from spam import score_message
from storage import Repository
from text_utils import sanitize_nick
import templates

log = logging.getLogger(__name__)


# Редактируемые из админ-панели настройки: ключ -> (тип, минимум, максимум).
SETTING_SPECS: dict[str, tuple[str, float, float]] = {
    "spam_preset": ("preset", 0, 0),
    "spam_score_threshold": ("int", 0, 100),
    "xp_stream_cap": ("int", 1, 100000),
    "announce_before_minutes": ("int", 0, 240),
    "order_window_minutes": ("int", 0, 240),
    "resolution_minutes": ("int", 0, 240),
    "result_minutes": ("int", 0, 240),
    "intermission_minutes": ("int", 0, 240),
    "arsenal_limit": ("int", 1, 100),
    "false_trail_percent": ("float", 0, 100),
    "intel_reserve_cap": ("int", 1, 100),
    "intel_reserve_bonus": ("float", 0, 1000),
}


def coerce_setting(key: str, value: Any) -> Any:
    spec = SETTING_SPECS.get(key)
    if spec is None:
        raise ValueError(f"unknown setting: {key}")
    kind, lo, hi = spec
    if kind == "preset":
        v = str(value or "").strip().lower()
        if v not in ("soft", "medium", "hard"):
            raise ValueError("spam_preset must be soft|medium|hard")
        return v
    try:
        if kind == "int":
            f = float(value)
            if f != int(f):
                raise ValueError
            v = int(f)
        else:
            v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if v < lo or v > hi:
        raise ValueError(f"{key} must be between {lo:g} and {hi:g}")
    return v


def load_runtime_config(config: Config, repo: Repository) -> tuple[Config, dict[str, Any]]:
    """Поднимает сохранённые настройки и активный канал из БД (fallback — .env)."""
    applied: dict[str, Any] = {}
    raw = repo.get_meta("runtime_settings", "")
    if raw:
        try:
            data = json.loads(raw)
        except Exception:
            data = None
        if isinstance(data, dict):
            for k, v in data.items():
                if k in SETTING_SPECS:
                    try:
                        applied[k] = coerce_setting(k, v)
                    except ValueError:
                        log.warning("Настройка %s=%r из БД проигнорирована", k, v)
    cfg = replace(config, **applied) if applied else config
    try:
        active = repo.get_active_channel()
    except Exception:
        active = None
    if active and active != cfg.channel:
        cfg = replace(cfg, channel=active)
    return cfg, applied


class Orchestrator:
    def __init__(self, config: Config, repo: Repository, sender: object) -> None:
        self.repo = repo
        config, self._runtime_settings = load_runtime_config(config, repo)
        self.config = config
        self.sender = sender
        self.parser = CommandParser(config.command_prefix)
        self._stopped: bool = repo.is_stopped()
        self._queue: asyncio.Queue[Message] = asyncio.Queue()
        self._join = JoinCommand(repo, config)
        self._status = StatusCommand(repo)
        self._stop = StopCommand(repo, config, self)
        self.cycle = MissionCycle(config, repo, self)
        self._craft = CraftCommands(repo, config, self)
        self._switch = SwitchCommands(repo, config, self)

        # Админ-панель: каналы, мониторинг, лента событий.
        self._irc_status: str = "disconnected"
        self._channel_switcher: Callable[[str | None], Awaitable[None]] | None = None
        self._active_channel: str = config.channel
        self._events: deque[dict[str, Any]] = deque(maxlen=100)
        self._online: dict[str, float] = {}
        self._online_window_sec: float = 15 * 60.0

        # Таймер тишины: 4 мин → №1, затем 10 / 10 мин, максимум 3 за стрим.
        self._idle_threshold: float = config.idle_first_minutes * 60.0
        self._idle_since: float = time.monotonic()
        self._idle_count: int = 0
        self._reminded: bool = False

        # Этап 6: антиспам
        self._seen_nicks: set[str] = set()
        self._last_user_msg: dict[str, tuple[str, float]] = {}
        self._welcome_invites: list[str] = []
        self._join_announces: list[str] = []
        self._last_batch_at: float = 0.0
        self._last_outgoing_at: float = 0.0

    @property
    def stopped(self) -> bool:
        return self._stopped

    @property
    def irc_status(self) -> str:
        return self._irc_status

    @property
    def active_channel(self) -> str:
        return self._active_channel

    @property
    def online_count(self) -> int:
        now = time.monotonic()
        cutoff = now - self._online_window_sec
        stale = [n for n, t in self._online.items() if t < cutoff]
        for n in stale:
            self._online.pop(n, None)
        return len(self._online)

    def recent_events(self, limit: int = 10) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 50))
        return list(self._events)[-limit:][::-1]

    def set_channel_switcher(self, callback: Callable[[str | None], Awaitable[None]] | None) -> None:
        """Регистрирует обработчик переключения IRC (вызывает main, не панель напрямую)."""
        self._channel_switcher = callback

    def set_irc_status(self, status: str) -> None:
        if status not in ("connected", "disconnected", "reconnecting", "connecting", "error"):
            status = "disconnected"
        self._irc_status = status
        stored = "connected" if status == "connected" else ("error" if status == "error" else "disconnected")
        if self._active_channel:
            try:
                self.repo.update_channel_status(self._active_channel, stored)
            except Exception:
                pass

    def get_settings(self) -> dict[str, Any]:
        c = self.config
        return {
            "spam_preset": c.spam_preset,
            "spam_score_threshold": c.spam_score_threshold,
            "xp_stream_cap": c.xp_stream_cap,
            "announce_before_minutes": c.announce_before_minutes,
            "order_window_minutes": c.order_window_minutes,
            "resolution_minutes": c.resolution_minutes,
            "result_minutes": c.result_minutes,
            "intermission_minutes": c.intermission_minutes,
            "arsenal_limit": getattr(c, "arsenal_limit", 3),
            "false_trail_percent": getattr(c, "false_trail_percent", 12.0),
            "intel_reserve_cap": getattr(c, "intel_reserve_cap", 3),
            "intel_reserve_bonus": getattr(c, "intel_reserve_bonus", 15.0),
        }

    def _apply_config(self, cfg: Config) -> None:
        self.config = cfg
        for obj in (self.cycle, self._join, self._status, self._stop, self._craft, self._switch):
            if hasattr(obj, "config"):
                obj.config = cfg
        if hasattr(self.cycle, "config"):
            self.cycle.config = cfg

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(updates, dict):
            raise ValueError("settings must be an object")
        clean: dict[str, Any] = {}
        for k, v in updates.items():
            if k in SETTING_SPECS:
                clean[k] = coerce_setting(k, v)
        if not clean:
            raise ValueError("no valid settings provided")
        cfg = replace(self.config, **clean)
        self._apply_config(cfg)
        self._runtime_settings.update(clean)
        self.repo.set_meta(
            "runtime_settings",
            json.dumps({k: getattr(cfg, k) for k in SETTING_SPECS}, ensure_ascii=False),
        )
        log.info("Настройки обновлены: %s", clean)
        return self.get_settings()

    async def activate_channel(self, name: str) -> dict[str, Any]:
        n = str(name or "").strip().lstrip("#").lower()
        ch = self.repo.get_channel(n)
        if ch is None:
            raise ValueError("channel not found")
        old = self._active_channel
        if old and old != n:
            self.repo.update_channel_status(old, "disconnected")
        if not self.repo.activate_channel(n):
            raise ValueError("cannot activate channel")
        self._active_channel = n
        self._apply_config(replace(self.config, channel=n))
        self.set_irc_status("connecting")
        if self._channel_switcher is not None:
            try:
                await self._channel_switcher(n)
            except Exception:
                self.set_irc_status("error")
                log.exception("Ошибка переключения канала на %s", n)
                raise
        return {"active": n, "channels": self.repo.list_channels(), "irc_status": self._irc_status}

    async def stop_channel(self, name: str | None = None) -> dict[str, Any]:
        n = str(name or "").strip().lstrip("#").lower()
        if n and n != self._active_channel:
            raise ValueError("can only stop the active channel")
        self.set_irc_status("disconnected")
        if self._channel_switcher is not None:
            await self._channel_switcher(None)
        return {"active": self._active_channel, "irc_status": self._irc_status}

    def set_stopped(self, stopped: bool) -> None:
        self._stopped = stopped
        log.info("Оркестратор: stopped=%s", stopped)

    async def enqueue(self, msg: Message) -> None:
        await self._queue.put(msg)

    async def welcome(self) -> None:
        if not self.repo.is_first_stream_done():
            text = templates.welcome_first_stream(self.config.first_mission_minutes)
        else:
            text = templates.welcome(self.config.first_mission_minutes)
            # репутация на следующих стримах
            states = [self.repo.get_faction_state(f) for f in Faction]
            rep_parts = [f"{FACTION_NAMES[s.faction]} — {s.reputation}" for s in states]
            text = text + " Репутация: " + ", ".join(rep_parts) + "."
        await self.send(text, exempt=True)

    async def send(self, text: str, *, exempt: bool = False) -> bool:
        if self._stopped:
            return False
        now = time.monotonic()
        limit = float(getattr(self.config, "spam_limit_sec", 5.0))
        if not exempt and (now - self._last_outgoing_at) < limit:
            return False
        self._last_outgoing_at = now
        await self.sender.send(text)
        return True

    def _is_duplicate(self, msg: Message) -> bool:
        key = msg.nick.lower()
        norm = " ".join(msg.text.strip().lower().split())
        prev = self._last_user_msg.get(key)
        now = time.monotonic()
        self._last_user_msg[key] = (norm, now)
        window = float(getattr(self.config, "duplicate_window_sec", 10.0))
        return prev is not None and prev[0] == norm and (now - prev[1]) < window

    async def _maybe_queue_welcome_invite(self, msg: Message, is_command: bool) -> None:
        nick = msg.nick.lower()
        player = self.repo.ensure_player(nick, now=time.time())
        # Уже присягнул — не приветствуем.
        if player.faction is not None:
            self._seen_nicks.add(nick)
            return
        # Уже приветствовали когда-то — молчим.
        if player.greeted:
            self._seen_nicks.add(nick)
            return
        # Не команда и первый раз видим в этом рантайме — помечаем и ставим в батч.
        if is_command:
            # команда — не приветствуем, но и не помечаем greeted
            self._seen_nicks.add(nick)
            return
        if nick in self._seen_nicks:
            return
        self._seen_nicks.add(nick)
        self.repo.mark_greeted(nick)
        safe = sanitize_nick(msg.nick)
        line = templates.pick(templates.WELCOME_INVITES, int(time.time() * 1000) + len(safe)).format(nick=safe)
        self._welcome_invites.append(line)

    async def flush_batches(self) -> None:
        if self._stopped:
            return
        now = time.monotonic()
        interval = float(getattr(self.config, "batch_interval_sec", 30.0))
        if now - self._last_batch_at < interval:
            return
        parts: list[str] = []
        join_batch: list[str] = []
        invite_batch: list[str] = []
        if self._join_announces:
            join_batch = self._join_announces[:10]
            if len(join_batch) == 1:
                parts.append(f"Присягнул: {join_batch[0]}.")
            else:
                parts.append("Присягнули: " + ", ".join(join_batch) + ".")
        if self._welcome_invites and not parts:
            invite_batch = self._welcome_invites[:5]
            parts.append(" ".join(invite_batch))
        if not parts:
            return
        sent = await self.send(" ".join(parts), exempt=False)
        if sent:
            self._last_batch_at = now
            if join_batch:
                self._join_announces = self._join_announces[len(join_batch):]
            if invite_batch:
                self._welcome_invites = self._welcome_invites[len(invite_batch):]

    async def check_idle(self) -> None:
        if self._stopped or self._idle_count >= self.config.idle_max_count:
            return
        if time.monotonic() - self._idle_since >= self._idle_threshold:
            text = templates.pick(templates.IDLE_REMINDERS, self._idle_count + 1)
            sent = await self.send(text, exempt=False)
            if not sent:
                return
            self._idle_count += 1
            self._reminded = True
            log.info("Напоминание о тишине №%d", self._idle_count)
            self._idle_since = time.monotonic()
            self._idle_threshold = self.config.idle_next_minutes * 60.0

    def _award_message_xp(self, msg: Message, *, is_command: bool) -> None:
        now = time.monotonic()
        mult = role_xp_multiplier(msg.tags)
        stream_cap = getattr(self.config, "xp_stream_cap", 200)
        hour_cap = getattr(self.config, "xp_hour_cap", 80)
        cd = float(getattr(self.config, "xp_message_cooldown_sec", 90.0))
        # +10 первое сообщение стрима (любое, включая команду)
        self.repo.award_xp(msg.nick, 10, now=now, multiplier=mult, stream_cap=stream_cap, hour_cap=hour_cap, message_cooldown_sec=cd, kind="first_message")
        # +4 за не-командное сообщение
        if not is_command:
            self.repo.award_xp(msg.nick, 4, now=now, multiplier=mult, stream_cap=stream_cap, hour_cap=hour_cap, message_cooldown_sec=cd, kind="message")

    def _format_top_players(self) -> str:
        top = self.repo.top_by_title_xp(limit=3)
        if not top:
            return "Топ зрителей: пока пусто."
        parts = []
        for i, p in enumerate(top, start=1):
            title = compute_title(p.missions_participated, p.missions_won, p.intel_used)
            parts.append(f"{i}) {sanitize_nick(p.nick)} — {title}, Ур. {compute_level(p.xp)} (XP {p.xp})")
        return "Топ зрителей: " + "; ".join(parts) + "."

    async def _handle_summary(self, msg: Message) -> None:
        from commands.stop import is_moderator
        if not is_moderator(msg, self.config):
            return
        states = [self.repo.get_faction_state(f) for f in Faction]
        by = {s.faction: s for s in states}

        def score(s):
            return s.stream_activity * 1.0 + s.stream_impact * 2.0 + s.stream_wins * 5.0

        top_state = max(states, key=lambda s: (score(s), s.stream_wins, s.stream_impact))
        top = FACTION_NAMES[top_state.faction]
        seed = (self.config.deterministic_seed or 0) + sum(s.stream_wins for s in states)
        impact = "/".join(f"{by[f].stream_impact}%" for f in Faction)
        rep = "/".join(str(by[f].reputation) for f in Faction)
        line = templates.pick(templates.FINAL_SUMMARY_VARIANTS, seed).format(
            top=top,
            impact=impact,
            rep=rep,
        )
        rep_parts = [f"{FACTION_NAMES[s.faction]} — {s.reputation}" for s in states]
        rep_line = "Репутация: " + ", ".join(rep_parts) + ". " + self._format_top_players()
        await self.sender.send(line)
        await self.sender.send(rep_line)
        self.repo.reset_stream_counters()
        self.repo.set_first_stream_done(True)
        log.info("Финальная сводка выдана модератором %s; стрим-счётчики сброшены", msg.nick)

    async def run(self) -> None:
        while True:
            try:
                msg = await asyncio.wait_for(self._queue.get(), timeout=0.05)
            except asyncio.TimeoutError:
                if not self._stopped:
                    await self.check_idle()
                    await self.flush_batches()
                    await self.cycle.tick()
                continue
            await self.handle_message(msg)

    async def handle_message(self, msg: Message) -> None:
        self._idle_since = time.monotonic()
        self._online[msg.nick.lower()] = time.monotonic()
        if len(self._online) > 2000:
            cutoff = time.monotonic() - self._online_window_sec
            self._online = {n: t for n, t in self._online.items() if t >= cutoff}
        if not self._reminded:
            self._idle_threshold = self.config.idle_first_minutes * 60.0

        cmd = self.parser.parse(msg.text)
        is_command = is_known(cmd)
        if is_command and cmd is not None:
            self._events.append({
                "nick": msg.nick,
                "command": cmd.name,
                "text": " ".join((msg.text or "").split())[:200],
                "at": time.time(),
            })
        is_duplicate = (not is_command) and self._is_duplicate(msg)

        # Spam scoring only for non-command messages.
        if not is_command:
            spam = score_message(msg.text, is_duplicate=is_duplicate, cfg=self.config)
            if spam.blocked:
                return
        else:
            # commands: keep old duplicate suppression irrelevant; duplicates of commands not suppressed
            pass

        # Track player presence
        self.repo.ensure_player(msg.nick, now=time.time())
        # Сохраняем последний известный множитель роли (для победного XP).
        self.repo.set_last_xp_multiplier(msg.nick, role_xp_multiplier(msg.tags))

        # XP: only for messages that passed spam scoring.
        self._award_message_xp(msg, is_command=is_command)

        await self._maybe_queue_welcome_invite(msg, is_command=is_command)

        if not is_command:
            await self.flush_batches()
            return
        assert cmd is not None
        if cmd.name == "стоп":
            await self._stop.handle(msg, cmd.args, stop=True)
            return
        if cmd.name == "старт":
            await self._stop.handle(msg, cmd.args, stop=False)
            return
        if cmd.name == "сводка":
            await self._handle_summary(msg)
            return
        if self._stopped:
            return
        if cmd.name == "вступить":
            reply = await self._join.handle(msg, cmd.args)
            if reply:
                if "присяга принята" in reply.lower():
                    player = self.repo.get_player(msg.nick)
                    if player and player.faction:
                        self._join_announces.append(
                            f"{sanitize_nick(msg.nick)} → {FACTION_NAMES[player.faction]}"
                        )
                else:
                    await self.send(reply, exempt=True)
        elif cmd.name == "статус":
            reply = await self._status.handle(msg, cmd.args)
            if reply:
                await self.send(reply, exempt=True)
        elif cmd.name == "разбор":
            payload = self.repo.last_mission_result()
            if payload:
                await self.send(MissionCycle.format_breakdown(payload), exempt=True)
        elif cmd.name == "рецепты":
            await self.send(await self._craft.recipes(msg, cmd.args), exempt=True)
        elif cmd.name == "крафт":
            reply = await self._craft.craft(msg, cmd.args)
            if reply:
                await self.send(reply, exempt=True)
        elif cmd.name == "использовать":
            reply = await self._craft.use(msg, cmd.args)
            if reply:
                await self.send(reply, exempt=True)
        elif cmd.name == "выдать_право":
            reply = await self._switch.grant_right(msg, cmd.args)
            if reply:
                await self.send(reply, exempt=True)
        elif cmd.name == "сменить":
            reply = await self._switch.switch(msg, cmd.args)
            if reply:
                await self.send(reply, exempt=True)
        else:
            await self.cycle.handle_command(msg, cmd.name, cmd.args)
        await self.flush_batches()
        if not self._stopped:
            await self.cycle.tick()


    def set_spam_preset(self, preset: str) -> None:
        self.update_settings({"spam_preset": preset})

    def get_mission_state(self) -> dict:
        c = self.cycle
        m = c.mission
        now = time.monotonic()
        remaining = max(0, int(c.phase_until - now))
        return {
            "phase": c.phase.value,
            "seconds_remaining": remaining,
            "mission_name": m.name if m else None,
            "mission_type": m.mtype.title if m else None,
            "mission_index": (m.index + 1) if m else 0,
            "threshold_override": m.threshold_override if m else None,
            "intel_published": m.intel_published if m else False,
            "orders": {f.value: (o.order_type if o else None) for f, o in (m.orders.items() if m else [])} if m else {},
            "participants": {f.value: (len(o.participants) if o else 0) for f, o in (m.orders.items() if m else [])} if m else {},
        }

    async def force_mission_start(self) -> str:
        if self._stopped:
            return "stopped"
        self.cycle.phase = self.cycle.phase.__class__.WAIT
        self.cycle.phase_until = time.monotonic() - 1
        await self.cycle.tick()
        return "started"

    async def force_phase_advance(self) -> str:
        if self._stopped:
            return "stopped"
        self.cycle.phase_until = time.monotonic() - 1
        await self.cycle.tick()
        return "advanced"

"""Цикл миссий: фазы, приказы, разрешение, публикация результата (Этапы 2–4)."""

from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass, field
from enum import Enum

from config import Config
from mission import FactionOrder, MissionResult, generate_mission, resolve_mission
from missions_data import ENEMY_NAMES, FACT_TEMPLATES, MissionType
from models import FACTION_NAMES, Faction, FactionState, Message, Resources
from narration import format_summary
from storage import Repository
from text_utils import plural_minutes

log = logging.getLogger(__name__)


class Phase(str, Enum):
    WAIT = "wait"  # до первого анонса / межмиссие
    ANNOUNCE = "announce"
    ORDER_WINDOW = "order_window"
    RESOLUTION = "resolution"
    RESULT = "result"


@dataclass
class ActiveMission:
    index: int
    name: str
    mtype: MissionType
    location: tuple[str, str, str]
    modifiers: list
    orders: dict[Faction, FactionOrder] = field(default_factory=dict)
    spent_tokens: dict[Faction, dict[str, tuple[str, int]]] = field(
        default_factory=lambda: {f: {} for f in Faction}
    )
    global_order_counter: int = 0
    result: MissionResult | None = None
    order_confirmations: list[str] = field(default_factory=list)
    last_confirm_sent_at: float = 0.0
    confirm_pending: bool = False
    # Разведка (Этап 4)
    intel_published: bool = False
    intel_fact_keys: list[str] = field(default_factory=list)
    intel_fact_texts: list[str] = field(default_factory=list)
    intel_false_index: int | None = None
    intel_enemy: str = ""
    # Этап 8
    threshold_override: int | None = None
    is_first_stream_mission: bool = False
    participation_awarded: set[str] = field(default_factory=set)


class MissionCycle:
    def __init__(self, config: Config, repo: Repository, sender: object) -> None:
        self.config = config
        self.repo = repo
        self.sender = sender
        self.phase = Phase.WAIT
        self.phase_until = time.monotonic() + max(
            0, config.first_mission_minutes - config.announce_before_minutes
        ) * 60.0
        self.mission: ActiveMission | None = None
        self.cooldown_notices: dict[str, float] = {}

    async def send(self, text: str, *, exempt: bool = True) -> None:
        send = self.sender.send
        try:
            await send(text, exempt=exempt)
        except TypeError:
            await send(text)

    async def tick(self) -> None:
        if self.phase == Phase.ORDER_WINDOW and self.mission:
            await self._maybe_publish_intel()
            if self.mission.confirm_pending:
                if time.monotonic() - self.mission.last_confirm_sent_at >= 1.0:
                    await self.send(" ".join(self.mission.order_confirmations))
                    self.mission.order_confirmations.clear()
                    self.mission.confirm_pending = False
                    self.mission.last_confirm_sent_at = time.monotonic()
        if time.monotonic() + 0.001 < self.phase_until:
            return
        if self.phase == Phase.WAIT:
            await self._start_announce()
        elif self.phase == Phase.ANNOUNCE:
            await self._start_order_window()
        elif self.phase == Phase.ORDER_WINDOW:
            await self._start_resolution()
        elif self.phase == Phase.RESOLUTION:
            await self._publish_result()
        elif self.phase == Phase.RESULT:
            self.phase = Phase.WAIT
            self.phase_until = time.monotonic() + self.config.intermission_minutes * 60.0

    async def _start_announce(self) -> None:
        idx = self.mission.index + 1 if self.mission else 0
        counts = self._active_counts()
        name, mtype, location, mods = generate_mission(self.config, idx, counts)
        threshold_override = None
        is_first = False
        # Первый стрим: первая миссия — одноразовый Штурм, порог 35.
        if idx == 0 and not self.repo.is_first_stream_done():
            from missions_data import MISSION_TYPES
            mtype = next(mt for mt in MISSION_TYPES if mt.key == "assault")
            threshold_override = 35
            is_first = True
        self.mission = ActiveMission(idx, name, mtype, location, mods, threshold_override=threshold_override, is_first_stream_mission=is_first)
        self.phase = Phase.ANNOUNCE
        self.phase_until = time.monotonic() + self.config.announce_before_minutes * 60.0
        flavor = mtype.flavor.format(
            LOCATION=location[1], LOCATION_GEN=location[2]
        )
        text = (
            f'Миссия "{name}" начнётся через '
            f"{plural_minutes(self.config.announce_before_minutes)}. "
            f"Тип: {mtype.title}. {flavor} "
            "Команды: !атака, !оборона, !саботаж, !разведка, !потратить. "
            f"Окно приказов — {plural_minutes(self.config.order_window_minutes)}."
        )
        await self.send(text)
        await self._send_reserve_warning()
        log.info("Анонс миссии №%d: %s (%s)%s", idx + 1, name, mtype.title, " [первая]" if is_first else "")

    async def _send_reserve_warning(self) -> None:
        parts = []
        for f in Faction:
            state = self.repo.get_faction_state(f)
            if state.intel_reserve > 0:
                parts.append(f"{FACTION_NAMES[f]} (запас {state.intel_reserve})")
        if not parts:
            return
        import templates as _tpl
        seed = (self.config.deterministic_seed or 0) + (self.mission.index if self.mission else 0)
        await self.send(_tpl.pick(_tpl.RESERVE_WARNINGS, seed).format(factions=", ".join(parts)))

    async def _start_order_window(self) -> None:
        self.phase = Phase.ORDER_WINDOW
        self.phase_until = time.monotonic() + self.config.order_window_minutes * 60.0
        log.info("Окно приказов открыто")

    async def _maybe_publish_intel(self) -> None:
        if self.mission is None or self.mission.intel_published:
            return
        # За 3 минуты до конца окна = через 2 минуты после открытия (окно 5 мин).
        elapsed = self.config.order_window_minutes * 60.0 - (self.phase_until - time.monotonic())
        if elapsed + 0.001 < 2 * 60.0:
            return
        intel_factions = [f for f, o in self.mission.orders.items() if o.order_type == "intel"]
        if not intel_factions:
            self.mission.intel_published = True
            return

        rng = random.Random(self.config.deterministic_seed + self.mission.index * 7919 + 555)
        fact_count = 2
        best_reserve = max(self.repo.get_faction_state(f).intel_reserve for f in intel_factions)
        if self.mission.mtype.key == "sacrifice":
            fact_count = 4
        elif best_reserve >= 2:
            fact_count = 3
        # Разведдрон: +1 факт, расходуется автоматически.
        for f in intel_factions:
            state = self.repo.get_faction_state(f)
            if "разведдрон" in state.arsenal:
                state.arsenal.remove("разведдрон")
                self.repo.update_faction(f, arsenal=state.arsenal)
                fact_count += 1
                break

        mod_keys = [m.key for m in self.mission.modifiers]
        rng.shuffle(mod_keys)
        chosen = mod_keys[: max(1, min(fact_count, len(mod_keys)))]
        self.mission.intel_enemy = rng.choice(ENEMY_NAMES)
        false_index = None
        false_pct = float(getattr(self.config, "false_trail_percent", 12.0))
        if rng.random() * 100.0 < false_pct and chosen:
            false_index = rng.randrange(len(chosen))

        texts = []
        for i, key in enumerate(chosen):
            t = FACT_TEMPLATES[key].format(ENEMY_NAME=self.mission.intel_enemy)
            if i == false_index:
                # Ложь: инвертируем смысл простым маркером для сводки; факт публикуется как есть.
                pass
            texts.append(t)
        # Если ложный след — подменим ложный факт на правдоподобную ложь.
        if false_index is not None:
            key = chosen[false_index]
            texts[false_index] = self._false_fact(key, rng)

        self.mission.intel_fact_keys = chosen
        self.mission.intel_fact_texts = texts
        self.mission.intel_false_index = false_index
        self.mission.intel_published = True
        await self.send("Шёпот разведки: " + " ".join(texts) + " Решайте, пока окно не закрылось.")
        log.info("Разведка опубликована: %s (ложь=%s)", chosen, false_index)

    def _false_fact(self, key: str, rng: random.Random) -> str:
        opposites = {
            "firepower": "Туман глушит саботаж: -20% к саботажу.",
            "fog": "Миссия настроена на огонь: +30% к атаке.",
            "hidden_enemy": "Порог ниже обычного: -10.",
            "low_threshold": "Порог выше обычного: +10.",
            "high_threshold": "Порог ниже обычного: -10.",
            "fragile_target": "Эхо Войны: +10% к обороне, -10% к атаке.",
            "war_echo": "Хрупкая цель: +20% к атаке, но провал = двойной дебаф.",
        }
        return opposites.get(key, "Порог ниже обычного: -10.")

    async def _start_resolution(self) -> None:
        assert self.mission is not None
        self.mission.confirm_pending = False
        self.mission.order_confirmations.clear()
        # Применяем исходы разведки/таяния запаса до расчёта боя.
        for f in Faction:
            state = self.repo.get_faction_state(f)
            order = self.mission.orders.get(f)
            used_intel = order is not None and order.order_type == "intel"
            if used_intel:
                reserve_cap = max(1, int(getattr(self.config, "intel_reserve_cap", 3)))
                reserve_bonus = float(getattr(self.config, "intel_reserve_bonus", 15.0))
                new_reserve = min(reserve_cap, state.intel_reserve + 1)
                state.resources.seals += 1
                # Бонус бафа: +15% (настраиваемо) если запас достиг потолка, иначе +10%
                intel_buff = f"+{reserve_bonus:g}%" if new_reserve >= reserve_cap else "+10%"
                self.repo.update_faction(
                    f, resources=state.resources, intel_reserve=new_reserve, status=intel_buff,
                )
            elif state.intel_reserve > 0:
                self.repo.update_faction(f, intel_reserve_delta=-1)

        states = {f: self.repo.get_faction_state(f) for f in Faction}
        self.mission.result = resolve_mission(
            mission_name=self.mission.name,
            location=self.mission.location[2],
            mtype=self.mission.mtype,
            mods=self.mission.modifiers,
            orders=self.mission.orders,
            states=states,
            config=self.config,
            threshold_override=self.mission.threshold_override,
        )
        self.phase = Phase.RESOLUTION
        self.phase_until = time.monotonic() + self.config.resolution_minutes * 60.0
        log.info("Разрешение: %s", self.mission.result.verdict)

    async def _publish_result(self) -> None:
        assert self.mission is not None and self.mission.result is not None
        res = self.mission.result

        # Определяем победителей для XP/титулов (только явный лидер, только реальные участники).
        candidates = [f for f, o in self.mission.orders.items() if o.order_type != "intel"]
        winner_factions: set[Faction] = set()
        if candidates:
            impacts = {f: res.impact.get(f, 0) for f in candidates}
            best = max(impacts.values()) if impacts else 0
            leaders = [f for f, v in impacts.items() if v == best]
            is_clear = len(leaders) == 1 and best > 0
            if self.mission.mtype.family == "pve":
                # PvE: порог должен быть взят и лидер явный
                if res.winner is not None and is_clear:
                    winner_factions = {leaders[0]}
            else:
                # Соревновательная/смешанная: явный лидер
                if is_clear:
                    winner_factions = {leaders[0]}

        for faction in Faction:
            state = self.repo.get_faction_state(faction)
            gain = dict(res.loot.get(faction, {}))
            items = self.mission.orders[faction].items if faction in self.mission.orders else []
            rituals = self.mission.orders[faction].rituals if faction in self.mission.orders else []
            prev_status = state.status or ""

            # Профильные ресурсы (бонус к добыче) + бонусы Синдиката/Протокола
            if sum(gain.values()) > 0:
                profile = {
                    Faction.A: "ore",
                    Faction.B: "fuel",
                    Faction.C: "seals",
                    Faction.D: "samples",
                }.get(faction)
                if profile:
                    gain[profile] = gain.get(profile, 0) + 1
                # Легион: слабее добывает топливо
                if faction == Faction.A:
                    gain["fuel"] = max(0, gain.get("fuel", 0) - 1)
                # Протокол Оптимизации: +2 к добыче всех ресурсов
                if "протокол оптимизации" in items:
                    for k in ("ore", "fuel", "seals", "samples"):
                        gain[k] = gain.get(k, 0) + 2

            # Штрафы добычи от статуса прошлого хода / ритуалов (применяем к начислению)
            if sum(gain.values()) > 0:
                if "-10% добыча" in prev_status or "кровавый алтарь" in items:
                    # Кровавый Алтарь: -10% к добыче на следующую миссию (статус уже был)
                    pass
                if "-10% добыча" in prev_status:
                    for k in list(gain.keys()):
                        gain[k] = max(0, round(gain[k] * 0.9))
                elif "-5% добыча" in prev_status:
                    for k in list(gain.keys()):
                        gain[k] = max(0, round(gain[k] * 0.95))

            state.resources.apply(gain)
            new_status = res.status_delta[faction]
            # Жертвенная Чаша: пометка (основной статус уже в status_delta; не дублируем)
            if "жертвенная чаша" in items and new_status and "-5% оборона" not in new_status:
                base = new_status
                new_status = base + "; -5% оборона"
            # Фракция-разведчик уже получила баф разведки в _start_resolution.
            order = self.mission.orders.get(faction)
            if order is not None and order.order_type == "intel":
                new_status = self.repo.get_faction_state(faction).status
            participated = 1 if (self.mission and faction in self.mission.orders) else 0
            won = 1 if res.winner == faction else 0
            self.repo.update_faction(
                faction,
                resources=state.resources,
                status=new_status,
                clear_status=new_status is None,
                impact_delta=res.impact[faction],
                reputation_delta=won,
                stream_wins_delta=won,
                stream_activity_delta=participated,
            )

            # Этап 8: победа/XP только реальным участникам (приказ, не разведка).
            if faction in winner_factions:
                participants = set()
                if order is not None and order.order_type != "intel":
                    participants = set(order.participants)
                for nick in participants:
                    self.repo.record_win(nick)
                    mult = self.repo.get_last_xp_multiplier(nick)
                    self.repo.award_xp(nick, 10, now=time.monotonic(), multiplier=mult,
                                       stream_cap=getattr(self.config, 'xp_stream_cap', 200),
                                       hour_cap=getattr(self.config, 'xp_hour_cap', 80),
                                       message_cooldown_sec=float(getattr(self.config, 'xp_message_cooldown_sec', 90.0)),
                                       kind="win")
        self.repo.save_mission_result(self.serialize_result(res, self.mission))
        participants = {f: len(self.mission.orders[f].participants) if f in self.mission.orders else 0 for f in Faction}
        summary = format_summary(
            res,
            seed=self.config.deterministic_seed + self.mission.index * 7919,
            participants=participants,
        )
        # Атмосферный блок: жертва (Этап 6).
        if self.mission and any("жертвенная бомба" in o.items for o in self.mission.orders.values()):
            import templates as _tpl
            seed = (self.config.deterministic_seed or 0) + self.mission.index + 33
            summary += " " + _tpl.pick(_tpl.SACRIFICE_LINES, seed)
        if self.mission.intel_false_index is not None:
            intel_faction = next((f for f, o in self.mission.orders.items() if o.order_type == "intel"), None)
            fname = FACTION_NAMES[intel_faction] if intel_faction else "Разведка"
            import templates as _tpl
            seed = (self.config.deterministic_seed or 0) + (self.mission.index if self.mission else 0) + 17
            summary += " " + _tpl.pick(_tpl.FALSE_TRAIL_LINES, seed).format(faction=fname)
        await self.send(summary)
        self.phase = Phase.RESULT
        self.phase_until = time.monotonic() + self.config.result_minutes * 60.0
        log.info("Результат миссии опубликован")

    @staticmethod
    def serialize_result(res: MissionResult, mission: ActiveMission | None = None) -> str:
        payload = {
            "mission_name": res.mission_name,
            "mission_type": res.mission_type.key,
            "location": res.location,
            "threshold": res.threshold,
            "modifiers": [m.key for m in res.modifiers],
            "verdict": res.verdict,
            "winner": res.winner.value if res.winner else None,
            "lines": [
                {
                    "faction": l.faction.value,
                    "base": l.base,
                    "mods": l.mods,
                    "total": l.total,
                    "verdict": l.verdict,
                }
                for l in res.lines
            ],
        }
        if mission is not None:
            payload["intel_fact_keys"] = mission.intel_fact_keys
            payload["intel_fact_texts"] = mission.intel_fact_texts
            payload["intel_false_index"] = mission.intel_false_index
        return json.dumps(payload, ensure_ascii=False)

    @staticmethod
    def format_breakdown(payload: str) -> str:
        data = json.loads(payload)
        blocks = [f'Разбор миссии "{data["mission_name"]}".']
        for line in data["lines"]:
            blocks.append(
                f'{FACTION_NAMES[Faction(line["faction"])]}: '
                f'База {line["base"]}. Модификаторы: {", ".join(line["mods"])}. '
                f'Итог: {line["total"]}. Порог/соперник: {data["threshold"]}. '
                f'Вердикт: {line["verdict"]}.'
            )
        blocks.append(
            "Скрытые модификаторы: "
            + ", ".join(data["modifiers"])
            + f'. Вердикт миссии: {data["verdict"]}'
        )
        fact_texts = data.get("intel_fact_texts") or []
        if fact_texts:
            false_idx = data.get("intel_false_index")
            facts = []
            for i, t in enumerate(fact_texts):
                facts.append(t + (" (ложь)" if i == false_idx else ""))
            blocks.append("Разведка: " + " ".join(facts))
        return " ".join(blocks)

    def _active_counts(self) -> dict[Faction, int]:
        counts = {f: 0 for f in Faction}
        for row in self.repo.snapshot()["players"]:
            if row["faction"]:
                counts[Faction(row["faction"])] += 1
        return counts

    def _player_faction(self, nick: str) -> Faction | None:
        player = self.repo.get_player(nick)
        return player.faction if player else None

    async def handle_command(self, msg: Message, name: str, args: tuple[str, ...]) -> None:
        if name in ("атака", "оборона", "саботаж", "потратить", "разведка", "жертва", "ритуал") and self.phase != Phase.ORDER_WINDOW:
            await self.send("Окно закрыто")
            return
        if name == "порча":
            faction = self._player_faction(msg.nick)
            if faction is None:
                await self.send("Ты ещё не присягнул. !вступить A/B/C/D")
                return
            state = self.repo.get_faction_state(faction)
            status = state.status or "нет"
            if "Порча" in status or "порча" in status.lower():
                await self.send(f"{FACTION_NAMES[faction]}: статус Порчи — {status}.")
            else:
                await self.send(f"{FACTION_NAMES[faction]}: Порчи нет. Статус: {status}.")
            return
        if name not in ("атака", "оборона", "саботаж", "потратить", "разведка", "жертва", "ритуал") or self.mission is None:
            return

        faction = self._player_faction(msg.nick)
        if faction is None:
            await self.send("Ты ещё не присягнул. !вступить A/B/C/D")
            return

        order = self.mission.orders.get(faction)
        if name == "потратить":
            await self._handle_spend(msg, faction, args)
            return
        if name == "жертва":
            await self._handle_sacrifice(msg, faction, args)
            return
        if name == "ритуал":
            await self._handle_ritual(msg, faction, args)
            return

        # Секта Разлома не использует разведку (вместо неё ритуал Печать Разлома).
        if name == "разведка" and faction == Faction.D:
            await self.send("Секта Разлома не ведёт разведку. Используй !ритуал печать_разлома.")
            return

        now = time.monotonic()
        if order is not None and now - order.order_at < self.config.order_change_cooldown_sec:
            await self.send("Слишком рано для смены приказа")
            return

        self.mission.global_order_counter += 1
        order_type = "intel" if name == "разведка" else ORDER_TYPES[name]
        self.mission.orders[faction] = FactionOrder(
            faction=faction,
            order_type=order_type,
            order_at=now,
            order_global_at=self.mission.global_order_counter,
            spent=dict(self.mission.spent_tokens[faction]),
            participants=(order.participants if order else set()) | {msg.nick.lower()},
            items=list(order.items) if order else [],
            sacrifice_bonus=dict(order.sacrifice_bonus) if order else {},
            rituals=list(order.rituals) if order else [],
        )
        # Этап 8: учёт участия / разведки / XP
        nick = msg.nick.lower()
        if name == "разведка":
            # разведка: не считается участием в миссии, но считается разведкой
            if f"intel:{self.mission.index}:{nick}" not in self.mission.participation_awarded:
                self.mission.participation_awarded.add(f"intel:{self.mission.index}:{nick}")
                self.repo.record_intel(nick)
        else:
            key = f"part:{self.mission.index}:{nick}"
            if key not in self.mission.participation_awarded:
                self.mission.participation_awarded.add(key)
                self.repo.record_participation(nick)
                from models import role_xp_multiplier
                mult = role_xp_multiplier(getattr(msg, 'tags', {}) or {})
                self.repo.award_xp(nick, 15, now=time.monotonic(), multiplier=mult,
                                   stream_cap=getattr(self.config, 'xp_stream_cap', 200),
                                   hour_cap=getattr(self.config, 'xp_hour_cap', 80),
                                   message_cooldown_sec=float(getattr(self.config, 'xp_message_cooldown_sec', 90.0)),
                                   kind="mission_participation")
        label = "разведка" if name == "разведка" else ORDER_LABELS[name]
        self._queue_confirmation(faction, label)
        log.info("Приказ %s от %s (%s): %s", faction.value, msg.nick, name, self.mission.name)

    def _queue_confirmation(self, faction: Faction, order_label: str) -> None:
        assert self.mission is not None
        line = f"{FACTION_NAMES[faction]}: приказ — {order_label}. Зафиксировано."
        self.mission.order_confirmations = [
            s for s in self.mission.order_confirmations
            if not s.startswith(f"{FACTION_NAMES[faction]}:")
        ]
        self.mission.order_confirmations.append(line)
        self.mission.confirm_pending = True

    async def _handle_sacrifice(self, msg: Message, faction: Faction, args: tuple[str, ...]) -> None:
        if faction != Faction.D:
            await self.send("Жертва доступна только Секте Разлома.")
            return
        resource, target = parse_sacrifice_arg(args)
        if resource is None or target is None:
            await self.send("Формат: !жертва <руда|топливо|печати|образцы>")
            return
        state = self.repo.get_faction_state(faction)
        cost = 3
        if getattr(state.resources, resource) < cost:
            now = time.monotonic()
            key = f"{msg.nick.lower()}:sac:{resource}"
            if now - self.cooldown_notices.get(key, 0.0) < 60.0:
                return
            self.cooldown_notices[key] = now
            await self.send(f"Недостаточно ресурсов для жертвы: нужно {cost}, есть {getattr(state.resources, resource)}")
            return
        setattr(state.resources, resource, getattr(state.resources, resource) - cost)
        self.repo.update_faction(faction, resources=state.resources)
        order = self.mission.orders.get(faction)
        bonus = 8
        if order is None:
            self.mission.global_order_counter += 1
            order = FactionOrder(
                faction=faction,
                order_type=target,
                order_at=time.monotonic(),
                order_global_at=self.mission.global_order_counter,
                spent=dict(self.mission.spent_tokens[faction]),
                participants={msg.nick.lower()},
                sacrifice_bonus={target: bonus},
            )
            self.mission.orders[faction] = order
        else:
            order.sacrifice_bonus[target] = order.sacrifice_bonus.get(target, 0) + bonus
            order.participants.add(msg.nick.lower())
        # blood sacrifice (seals/samples) marks porcha risk flag
        if resource in ("seals", "samples"):
            order.rituals = list(order.rituals)  # ensure list
            if "кровавая_жертва" not in order.rituals:
                order.rituals.append("кровавая_жертва")
        label = ORDER_LABELS.get(target, target)
        await self.send(f"Секта Разлома: жертва принята (+{bonus} к {label}).")
        log.info("Жертва %s (+%d %s) у фракции %s", resource, bonus, target, faction.value)

    async def _handle_ritual(self, msg: Message, faction: Faction, args: tuple[str, ...]) -> None:
        if faction != Faction.D:
            await self.send("Ритуалы доступны только Секте Разлома.")
            return
        ritual = parse_ritual_arg(args)
        if ritual is None:
            await self.send("Ритуалы: разлом, одержимость, пожирание, печать_разлома.")
            return
        order = self.mission.orders.get(faction)
        if order is not None and any(r in RITUAL_SPECS for r in order.rituals):
            await self.send("Ритуал уже проведён в этом окне.")
            return
        spec = RITUAL_SPECS[ritual]
        state = self.repo.get_faction_state(faction)
        missing = []
        for k, v in spec["cost"].items():
            have = getattr(state.resources, k)
            if have < v:
                missing.append(f"{RESOURCE_LABELS_RU.get(k,k)} {v-have}")
        if missing:
            await self.send("Недостаточно ресурсов для ритуала: " + ", ".join(missing))
            return
        for k, v in spec["cost"].items():
            setattr(state.resources, k, getattr(state.resources, k) - v)
        self.repo.update_faction(faction, resources=state.resources)
        if order is None:
            self.mission.global_order_counter += 1
            order = FactionOrder(
                faction=faction,
                order_type="sabotage",
                order_at=time.monotonic(),
                order_global_at=self.mission.global_order_counter,
                spent=dict(self.mission.spent_tokens[faction]),
                participants={msg.nick.lower()},
                rituals=[ritual],
            )
            self.mission.orders[faction] = order
        else:
            order.rituals.append(ritual)
            order.participants.add(msg.nick.lower())
        # special effect: печать разлома reveals own order
        if ritual == "печать_разлома":
            label = ORDER_LABELS.get({"attack":"атака","defense":"оборона","sabotage":"саботаж"}.get(order.order_type, order.order_type), order.order_type)
            await self.send(f"Секта Разлома проводит ритуал «Печать Разлома». Приказ раскрыт: {label}. (+10% к импакту)")
        else:
            await self.send(f"Секта Разлома проводит ритуал «{spec['title']}». {spec['flavor']}")
        log.info("Ритуал %s у фракции %s", ritual, faction.value)

    async def _handle_spend(self, msg: Message, faction: Faction, args: tuple[str, ...]) -> None:
        resource, target = parse_spend_args(args)
        if resource is None or target is None:
            return
        state = self.repo.get_faction_state(faction)
        if getattr(state.resources, resource) <= 0:
            now = time.monotonic()
            key = f"{msg.nick.lower()}:{resource}"
            if now - self.cooldown_notices.get(key, 0.0) < 60.0:
                return
            self.cooldown_notices[key] = now
            await self.send(f"Недостаточно ресурсов: {RESOURCE_NAMES[resource]} 0")
            return

        setattr(state.resources, resource, getattr(state.resources, resource) - 1)
        self.repo.update_faction(faction, resources=state.resources)
        prev = self.mission.spent_tokens[faction].get(resource, (target, 0))
        self.mission.spent_tokens[faction][resource] = (target, prev[1] + 1)
        order = self.mission.orders.get(faction)
        if order is not None:
            order.spent = dict(self.mission.spent_tokens[faction])
            order.participants.add(msg.nick.lower())
        else:
            self.mission.global_order_counter += 1
            self.mission.orders[faction] = FactionOrder(
                faction=faction,
                order_type=target,
                order_at=time.monotonic(),
                order_global_at=self.mission.global_order_counter,
                spent=dict(self.mission.spent_tokens[faction]),
                participants={msg.nick.lower()},
            )
        log.info("Трата %s → %s у фракции %s", resource, target, faction.value)


RESOURCE_NAMES = {"ore": "руда", "fuel": "топливо"}
ORDER_TYPES = {"атака": "attack", "оборона": "defense", "саботаж": "sabotage"}
ORDER_LABELS = {"атака": "атака", "оборона": "оборона", "саботаж": "саботаж", "attack": "атака", "defense": "оборона", "sabotage": "саботаж"}
RESOURCE_ALIASES = {
    "руда": "ore", "руду": "ore", "ore": "ore",
    "топливо": "fuel", "fuel": "fuel",
}
TARGET_ALIASES = {
    "оборона": "defense", "оборону": "defense", "defense": "defense",
    "атака": "attack", "атаку": "attack", "attack": "attack",
    "саботаж": "sabotage", "sabotage": "sabotage",
}
VALID_SPENDS = {("ore", "defense"), ("fuel", "attack"), ("fuel", "sabotage")}

RESOURCE_LABELS_RU = {"ore": "руда", "fuel": "топливо", "seals": "печати", "samples": "образцы"}
SACRIFICE_ALIASES = {
    "руда": ("ore", "defense"), "руду": ("ore", "defense"), "ore": ("ore", "defense"),
    "топливо": ("fuel", "attack"), "fuel": ("fuel", "attack"),
    "печати": ("seals", "sabotage"), "печать": ("seals", "sabotage"), "seals": ("seals", "sabotage"),
    "образцы": ("samples", "sabotage"), "образец": ("samples", "sabotage"), "samples": ("samples", "sabotage"),
}

RITUAL_SPECS = {
    "разлом": {
        "title": "Разлом",
        "cost": {"fuel": 2, "samples": 1},
        "flavor": "Трещина открыта: +25% к саботажу, но -10% к обороне.",
    },
    "одержимость": {
        "title": "Одержимость",
        "cost": {"ore": 1, "samples": 2},
        "flavor": "Демон внутри: +20% к атаке, но есть риск Порчи.",
    },
    "пожирание": {
        "title": "Пожирание",
        "cost": {"samples": 2},
        "flavor": "Тьма пожирает: +10 к саботажу, но -5% к добыче на следующую миссию.",
    },
    "печать_разлома": {
        "title": "Печать Разлома",
        "cost": {"seals": 2, "samples": 1},
        "flavor": "Метка поставлена: +10% к импакту, приказ раскрыт.",
    },
}
RITUAL_ALIASES = {
    "разлом": "разлом",
    "одержимость": "одержимость",
    "пожирание": "пожирание",
    "печать_разлома": "печать_разлома",
    "печать": "печать_разлома",
    "печатьразлома": "печать_разлома",
    "печать_разлом": "печать_разлома",
}


def parse_spend_args(args: tuple[str, ...]) -> tuple[str | None, str | None]:
    if len(args) != 3 or args[1] != "на":
        return None, None
    resource = RESOURCE_ALIASES.get(args[0])
    target = TARGET_ALIASES.get(args[2])
    if (resource, target) not in VALID_SPENDS:
        return None, None
    return resource, target


def parse_sacrifice_arg(args: tuple[str, ...]) -> tuple[str | None, str | None]:
    if len(args) != 1:
        return None, None
    return SACRIFICE_ALIASES.get(args[0], (None, None))


def parse_ritual_arg(args: tuple[str, ...]) -> str | None:
    if not args:
        return None
    key = "_".join(args).lower().replace("ё", "е")
    key = key.replace(" ", "_")
    if key in RITUAL_ALIASES:
        return RITUAL_ALIASES[key]
    # try joined without underscore for "печать разлома"
    compact = "".join(args).lower().replace("ё", "е")
    return RITUAL_ALIASES.get(compact)

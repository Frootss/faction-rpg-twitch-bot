"""Выбор типа миссии, скрытых модификаторов и детерминированное разрешение (Этап 2)."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from config import Config
from missions_data import (
    HIDDEN_MODIFIERS,
    LOCATIONS,
    MISSION_CYCLE,
    MISSION_TYPES,
    ORDER_BASE,
    HiddenModifier,
    MissionType,
)
from models import FACTION_NAMES, Faction, FactionState


@dataclass
class FactionOrder:
    faction: Faction
    order_type: str  # attack | defense | sabotage | intel
    order_at: float = 0.0  # время фиксации приказа фракции
    order_global_at: float = 0.0  # порядковый номер фиксации среди всех фракций
    # ресурс → (целевой тип приказа, количество); трата не отменяется сменой приказа
    spent: dict[str, tuple[str, int]] = field(default_factory=dict)
    items: list[str] = field(default_factory=list)
    participants: set[str] = field(default_factory=set)
    sacrifice_bonus: dict[str, int] = field(default_factory=dict)  # target -> bonus
    rituals: list[str] = field(default_factory=list)


@dataclass
class ResolutionLine:
    faction: Faction
    base: int
    mods: list[str]
    total: int
    verdict: str


@dataclass
class MissionResult:
    mission_name: str
    mission_type: MissionType
    location: str
    threshold: int
    modifiers: list[HiddenModifier]
    lines: list[ResolutionLine]
    verdict: str
    winner: Faction | None
    impact: dict[Faction, int]
    loot: dict[Faction, dict[str, int]]
    status_delta: dict[Faction, str | None]
    last_order_faction: Faction | None


def choose_mission_type(
    rng: random.Random,
    index: int,
    active_counts: dict[Faction, int],
) -> MissionType:
    key = MISSION_CYCLE[index % len(MISSION_CYCLE)]
    total = sum(active_counts.values()) or 1
    dominant = max(active_counts.values()) / total > 0.5
    if rng.random() < 0.5:
        if dominant:
            key = rng.choice(("race", "sabotage"))
        elif all(v > 0 for v in active_counts.values()):
            key = rng.choice(("assault", "defense"))
    return next(mt for mt in MISSION_TYPES if mt.key == key)


def choose_modifiers(rng: random.Random) -> list[HiddenModifier]:
    pool = list(HIDDEN_MODIFIERS)
    rng.shuffle(pool)
    chosen: list[HiddenModifier] = []
    used_groups: set[str] = set()
    for mod in pool:
        if mod.conflict_group and mod.conflict_group in used_groups:
            continue
        chosen.append(mod)
        if mod.conflict_group:
            used_groups.add(mod.conflict_group)
        if len(chosen) == 3:
            break
    return chosen


def generate_mission(
    config: Config,
    index: int,
    active_counts: dict[Faction, int],
) -> tuple[str, MissionType, str, list[HiddenModifier]]:
    """Детерминированно по (DETERMINISTIC_SEED, index) выбирает миссию."""
    rng = random.Random(config.deterministic_seed + index * 7919)
    mtype = choose_mission_type(rng, index, active_counts)
    name = rng.choice(mtype.names)
    location_nom, location_loc, location_gen = rng.choice(LOCATIONS)
    modifiers = choose_modifiers(rng)
    return name, mtype, (location_nom, location_loc, location_gen), modifiers


def _modifier_percent(mods: list[HiddenModifier], target: str) -> int:
    return sum(m.percent for m in mods if m.target == target)


def resolve_mission(
    *,
    mission_name: str,
    location: str = "",
    mtype: MissionType,
    mods: list[HiddenModifier],
    orders: dict[Faction, FactionOrder],
    states: dict[Faction, FactionState],
    config: Config,
    threshold_override: int | None = None,
) -> MissionResult:
    active_nicks = {nick for o in orders.values() for nick in o.participants}
    participant_count = len(active_nicks)
    if mtype.key == "dilemma":
        # Дилемма: порог по среднему на фракцию, иначе недостижим при общем пороге.
        participant_count = max(1, round(participant_count / max(1, len(Faction))))
    threshold = 20 + 5 * participant_count
    threshold += sum(m.threshold_delta for m in mods)
    if threshold_override is not None:
        threshold = int(threshold_override) + sum(m.threshold_delta for m in mods)

    # Фракционные бонусы/слабости:
    # Легион: -25% к значению дебафа (округление вниз), профильная добыча: руда +1 / топливо -1.
    # Культ: при провале дебаф назначается даже лидеру импакта, профильная добыча: топливо +1.
    # Синдикат Химеры: -5% к базовой силе атаки (только атаки), предметы +1 к эффекту, профильная добыча: печати +1.
    # Секта Разлома: -5% к базовой силе атаки (только атаки), жертвы/ритуалы, профильная добыча: образцы +1.

    # Фракция с последним по времени приказом получает +10% (кроме разведки).
    last_order_faction: Faction | None = None
    combat_orders = [o for o in orders.values() if o.order_type != "intel"]
    if combat_orders:
        last_order_faction = max(
            combat_orders, key=lambda o: (o.order_global_at, o.order_at)
        ).faction

    totals: dict[Faction, int] = {}
    lines: list[ResolutionLine] = []
    for faction in Faction:
        order = orders.get(faction)
        state = states[faction]
        if order is None:
            lines.append(ResolutionLine(faction, 0, ["не участвовала"], 0, "не участвовала"))
            totals[faction] = 0
            continue
        if order.order_type == "intel":
            lines.append(ResolutionLine(faction, 0, ["разведка: фракция выбывает из миссии"], 0, "разведка"))
            totals[faction] = 0
            continue

        target = order.order_type
        base = ORDER_BASE[target]
        attack_penalty = faction in (Faction.C, Faction.D) and target == "attack" and mtype.key != "dilemma"
        if attack_penalty:
            base = round(base * 0.95)
        order_labels = {"attack": "атака", "defense": "оборона", "sabotage": "саботаж"}
        resource_labels = {"ore": "руда", "fuel": "топливо"}
        mods_text: list[str] = [f"база {order_labels[target]}={base}"]
        if attack_penalty:
            mods_text.append(f"{FACTION_NAMES[faction]} -5% к базе атаки")
        total = float(base)

        for resource, (spend_target, amount) in order.spent.items():
            if faction == Faction.B and resource == "fuel" and spend_target == "sabotage" and amount >= 3:
                bonus = 10 * (amount // 3) + 2 * (amount % 3)
                mods_text.append(
                    f"Культ: топливо×{amount} → +{bonus} к саботажу"
                )
            else:
                bonus = 2 * amount
                mods_text.append(
                    f"{resource_labels[resource]}×{amount} +{bonus} к {order_labels[spend_target]}"
                )
            total += bonus

        for sac_target, sac_bonus in (order.sacrifice_bonus or {}).items():
            if sac_target == target:
                total += sac_bonus
                mods_text.append(f"жертва +{sac_bonus} к {order_labels.get(target, target)}")

        hidden_pct = _modifier_percent(mods, target)
        if hidden_pct:
            total *= 1.0 + hidden_pct / 100.0
            mods_text.append(f"модификатор миссии {hidden_pct:+d}%")

        # Тип миссии влияет на тип приказа (раздел 6.1):
        # Оборона: !оборона даёт больше; Гонка: !оборона слабо.
        if mtype.key == "defense" and target == "defense":
            total *= 1.5
            mods_text.append("оборона в Обороне ×1.5")
        if mtype.key == "race" and target == "defense":
            total *= 0.5
            mods_text.append("оборона в Гонке ×0.5")
        if mtype.key == "sabotage" and target == "sabotage":
            total *= 1.5
            mods_text.append("саботаж в Саботаже ×1.5")

        # Ритуалы Секты Разлома
        rituals = set(order.rituals or [])
        if "разлом" in rituals:
            if target == "sabotage":
                total *= 1.25
                mods_text.append("ритуал Разлом +25% к саботажу")
            if target == "defense":
                total *= 0.90
                mods_text.append("ритуал Разлом -10% к обороне")
        if "одержимость" in rituals and target == "attack":
            total *= 1.20
            mods_text.append("ритуал Одержимость +20% к атаке")
        if "пожирание" in rituals and target == "sabotage":
            total += 10
            mods_text.append("ритуал Пожирание +10 к саботажу")

        # Статус фракции: баф +10% / дебаф -10% к итогу (не к порогу).
        status_text = state.status or ""
        # Порча баф: +10% к саботажу
        if "порча" in status_text.lower() and "+10%" in status_text and "саботаж" in status_text.lower():
            if target == "sabotage":
                total *= 1.10
                mods_text.append("Порча +10% к саботажу")
        elif "+10%" in status_text or "+15%" in status_text:
            pct = 15 if "+15%" in status_text else 10
            total *= 1.0 + pct / 100.0
            mods_text.append(f"баф +{pct}%")
        has_debuff = "-10%" in status_text or "-7%" in status_text
        clears_debuff = "ремкомплект" in order.items or "знамя дисциплины" in order.items
        # Порча дебаф: -10% к обороне
        if "порча" in status_text.lower() and "-10%" in status_text and "оборона" in status_text.lower():
            if target == "defense":
                total *= 0.90
                mods_text.append("Порча -10% к обороне")
            has_debuff = False  # already applied specifically
        if "-5% оборона" in status_text and target == "defense" and "порча" not in status_text.lower():
            total *= 0.95
            mods_text.append("Жертвенная Чаша -5% к обороне")
        if has_debuff and clears_debuff:
            mods_text.append("ремкомплект/Знамя: снят активный дебаф")
        elif has_debuff:
            pct = 10 if faction != Faction.A else 7
            total *= 1.0 - pct / 100.0
            mods_text.append(f"дебаф -{pct}%")

        if last_order_faction == faction:
            total *= 1.1
            mods_text.append("последняя команда +10%")

        # Использованные предметы (разд. 5).
        item_bonus_plus = 1 if faction == Faction.C else 0
        for item in order.items:
            if item == "щит":
                bonus = 5 if faction == Faction.A else 4
                bonus += item_bonus_plus
                total += bonus
                mods_text.append(f"щит +{bonus} к обороне")
            elif item == "взрывчатка":
                bonus = 5 + item_bonus_plus
                total += bonus
                mods_text.append(f"взрывчатка +{bonus} к атаке/саботажу")
            elif item == "знамя дисциплины":
                total *= 1.15
                mods_text.append("Знамя Дисциплины +15% к обороне")
            elif item == "жертвенная чаша":
                bonus = 10 + item_bonus_plus
                total += bonus
                mods_text.append(f"Жертвенная Чаша +{bonus} к саботажу")
            elif item == "протокол оптимизации":
                # экономический эффект применяется при луте/крафте; в бою нейтрален
                mods_text.append("Протокол Оптимизации активен")
            elif item == "печать разлома":
                if target == "sabotage":
                    total *= 1.10
                    mods_text.append("Печать Разлома +10% к саботажу")
                if target == "defense":
                    total *= 0.95
                    mods_text.append("Печать Разлома -5% к обороне")
            elif item == "сосуд одержимости":
                bonus = 15 + item_bonus_plus
                if target == "attack":
                    total *= 1.15
                    total += 0  # percent bonus; keep explicit
                    mods_text.append("Сосуд Одержимости +15% к атаке")
                else:
                    mods_text.append("Сосуд Одержимости (без бонуса вне атаки)")
            elif item == "кровавый алтарь":
                bonus = 10 + item_bonus_plus
                if target == "sabotage":
                    total += bonus
                    mods_text.append(f"Кровавый Алтарь +{bonus} к саботажу")
                else:
                    mods_text.append("Кровавый Алтарь (без бонуса вне саботажа)")

        totals[faction] = round(total)
        lines.append(ResolutionLine(faction, base, mods_text, totals[faction], ""))

    # Вердикт и импакт.
    competitive = mtype.family in ("competitive", "mixed")
    winner: Faction | None = None
    if mtype.family == "pve":
        passed = sum(totals.values()) >= threshold
        verdict = "Порог взят." if passed else "Порог не взят."
        winning_team = [f for f in Faction if f in orders]
    elif mtype.family == "mixed":
        passed = sum(totals.values()) >= threshold
        winner = max(Faction, key=lambda f: totals[f]) if passed else None
        verdict = ("Порог взят. " if passed else "Порог не взят. ") + (
            f"Победа: {FACTION_NAMES[winner]}." if winner else "Соперники не определились."
        )
        winning_team = [winner] if winner else []
    else:
        winner = max(Faction, key=lambda f: totals[f])
        passed = totals[winner] > 0
        verdict = f"Победа: {FACTION_NAMES[winner]}." if passed else "Все без приказов."
        winning_team = [winner] if passed else []

    total_sum = sum(totals.values()) or 1
    impact: dict[Faction, int] = {}
    for f in Faction:
        order = orders.get(f)
        if order is None or order.order_type == "intel":
            impact[f] = 0
        elif mtype.family == "competitive" and f == winner:
            impact[f] = 100
        else:
            impact[f] = round(100 * totals[f] / total_sum)
        # Ритуал Печать Разлома: +10% к импакту
        if order is not None and "печать_разлома" in (order.rituals or []):
            impact[f] = min(100, round(impact[f] * 1.1) if impact[f] > 0 else 10)

    # Добыча: LOOT_BASE × импакт/100; в соревновательной победитель получает полную.
    loot: dict[Faction, dict[str, int]] = {}
    for f in Faction:
        order = orders.get(f)
        if order is None or order.order_type == "intel" or (mtype.family == "pve" and not passed and impact[f] == 0):
            loot[f] = {}
            continue
        base_loot = config.loot_base if (mtype.family == "competitive" and f == winner) else round(
            config.loot_base * (impact[f] / 100)
        )
        if base_loot <= 0 and not (mtype.family == "pve" and passed):
            loot[f] = {}
            continue
        gain = {
            "ore": base_loot,
            "fuel": base_loot,
            "seals": max(1, base_loot // 2) if passed else 0,
        }
        if passed and (mtype.family == "pve" or f == winner):
            gain["samples"] = 1
        loot[f] = {k: v for k, v in gain.items() if v > 0}

    # Статусы на следующую миссию: ровно одна следующая миссия.
    status_delta: dict[Faction, str | None] = {}
    leader = max(Faction, key=lambda f: totals[f]) if orders else None
    for f in Faction:
        if f not in orders:
            status_delta[f] = states[f].status
            continue
        if orders[f].order_type == "intel":
            # Баф разведки выставляется в cycle._start_resolution (+10%/+15%).
            status_delta[f] = states[f].status
            continue
        item_list = orders[f].items
        rituals = set(orders[f].rituals or [])
        if passed and f in winning_team:
            status_delta[f] = "+15%" if (mtype.family == "pve" and impact[f] >= 50) else "+10%"
        elif passed:
            status_delta[f] = "+10%"
        elif not passed and "реликвия" in item_list:
            status_delta[f] = None
        elif f == leader and mtype.family == "pve" and f != Faction.B:
            status_delta[f] = None
        else:
            status_delta[f] = "-7%" if f == Faction.A else "-10%"

        # Спец-эффекты предметов/ритуалов
        extra = []
        if "жертвенная чаша" in item_list and status_delta[f] and status_delta[f].startswith("+"):
            extra.append("-5% оборона")
        if "пожирание" in rituals:
            extra.append("-5% добыча")
        if "кровавый алтарь" in item_list:
            extra.append("-10% добыча")

        # Секта Разлома: Порча
        if f == Faction.D:
            if passed and f in winning_team:
                status_delta[f] = "Порча: +10% саботаж"
            elif not passed:
                status_delta[f] = "Порча: -10% оборона"
            else:
                # passed but not in winning team (e.g. pve passed, no winner) - mild porcha boon? keep neutral/+10
                status_delta[f] = "+10%"
            # риск порчи от одержимости/сосуда/кровавой жертвы при провале
            risky = ("одержимость" in rituals) or ("сосуд одержимости" in item_list) or ("кровавая_жертва" in rituals)
            if risky and not passed:
                status_delta[f] = "Порча: -10% оборона"

        if extra and status_delta[f]:
            status_delta[f] = status_delta[f] + "; " + "; ".join(extra)
        elif extra:
            status_delta[f] = "; ".join(extra)

    for line in lines:
        line.verdict = (
            "успех" if (passed and line.faction in winning_team)
            else ("нейтрально" if passed else "провал")
        )

    return MissionResult(
        mission_name=mission_name,
        mission_type=mtype,
        location=location,
        threshold=threshold,
        modifiers=mods,
        lines=lines,
        verdict=verdict,
        winner=winner,
        impact=impact,
        loot=loot,
        status_delta=status_delta,
        last_order_faction=last_order_faction,
    )

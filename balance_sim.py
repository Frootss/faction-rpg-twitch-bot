"""Детерминированный симулятор баланса (4 фракции, Этап 9)."""

from __future__ import annotations

import csv
import random
from collections import defaultdict

from config import Config
from crafting import RECIPES_BY_KEY, craft
from mission import FactionOrder, generate_mission, resolve_mission
from models import Faction, FactionState, FACTION_NAMES


def _ensure_arsenal(state: FactionState, rng: random.Random) -> None:
    # keep some items around to exercise item effects
    if len(state.arsenal) >= 2:
        return
    candidates = []
    if state.faction == Faction.A:
        candidates = ["щит", "знамя дисциплины", "ремкомплект"]
    elif state.faction == Faction.B:
        candidates = ["взрывчатка", "жертвенная чаша", "реликвия"]
    elif state.faction == Faction.C:
        candidates = ["щит", "взрывчатка", "протокол оптимизации"]
    elif state.faction == Faction.D:
        candidates = ["взрывчатка", "сосуд одержимости", "кровавый алтарь", "печать разлома"]
    rng.shuffle(candidates)
    for key in candidates:
        recipe = RECIPES_BY_KEY.get(key)
        if not recipe:
            continue
        ok = craft(recipe, state)
        if ok[1]:
            break


def decide_order(rng: random.Random, faction: Faction, state: FactionState) -> dict:
    weights = {
        Faction.A: [("оборона", 5), ("атака", 3), ("саботаж", 1), ("разведка", 1)],
        Faction.B: [("саботаж", 5), ("атака", 2), ("оборона", 1), ("разведка", 1)],
        Faction.C: [("атака", 3), ("оборона", 3), ("саботаж", 2), ("разведка", 1)],
        Faction.D: [("саботаж", 4), ("атака", 3), ("оборона", 1), ("разведка", 1)],
    }[faction]
    commands, wts = zip(*weights)
    command = rng.choices(commands, weights=wts)[0]

    _ensure_arsenal(state, rng)
    items = []
    # use at most 1 item sometimes
    if state.arsenal and rng.random() < 0.35:
        # pick item that roughly matches
        for it in list(state.arsenal):
            if command == "оборона" and it in ("щит", "ремкомплект", "знамя дисциплины"):
                items = [it]; state.arsenal.remove(it); break
            if command == "атака" and it in ("взрывчатка", "сосуд одержимости"):
                items = [it]; state.arsenal.remove(it); break
            if command == "саботаж" and it in ("взрывчатка", "жертвенная чаша", "кровавый алтарь", "печать разлома"):
                items = [it]; state.arsenal.remove(it); break
        if not items and rng.random() < 0.3:
            it = state.arsenal.pop(0)
            items = [it]

    spent = {}
    if command == "оборона" and state.resources.ore > 0 and rng.random() < 0.6:
        spent["ore"] = ("defense", 1)
        state.resources.ore -= 1
    elif command == "атака" and state.resources.fuel > 0 and rng.random() < 0.5:
        spent["fuel"] = ("attack", 1)
        state.resources.fuel -= 1
    elif command == "саботаж" and state.resources.fuel > 0 and rng.random() < 0.5:
        spent["fuel"] = ("sabotage", 1)
        state.resources.fuel -= 1

    sacrifice_bonus = {}
    rituals = []
    if faction == Faction.D and command in ("атака", "саботаж", "оборона") and rng.random() < 0.25:
        # sacrifice
        if command == "саботаж" and state.resources.samples >= 3:
            state.resources.samples -= 3
            sacrifice_bonus["sabotage"] = 8
        elif command == "атака" and state.resources.fuel >= 3:
            state.resources.fuel -= 3
            sacrifice_bonus["attack"] = 8
        elif command == "оборона" and state.resources.ore >= 3:
            state.resources.ore -= 3
            sacrifice_bonus["defense"] = 8
        # ritual
        if not rituals and state.resources.samples >= 2 and rng.random() < 0.35:
            if command == "саботаж" and state.resources.fuel >= 2 and state.resources.samples >= 1:
                state.resources.fuel -= 2; state.resources.samples -= 1
                rituals.append("разлом")
            elif command == "атака" and state.resources.ore >= 1 and state.resources.samples >= 2:
                state.resources.ore -= 1; state.resources.samples -= 2
                rituals.append("одержимость")

    return {"command": command, "spent": spent, "items": items, "sacrifice_bonus": sacrifice_bonus, "rituals": rituals}


def simulate(n: int = 1000, seed: int = 1337) -> tuple[dict, list[str]]:
    rng = random.Random(seed)
    config = Config()
    stats = {f: {"wins": 0, "impact_sum": 0, "loot_sum": 0, "orders": 0, "intel": 0} for f in Faction}
    mission_type_counts = defaultdict(int)
    alerts = []

    for i in range(n):
        states = {f: FactionState(faction=f) for f in Faction}
        # seed some starting resources
        for f in Faction:
            states[f].resources.ore = 3
            states[f].resources.fuel = 3
            states[f].resources.seals = 2
            states[f].resources.samples = 2

        active_counts = {f: 3 for f in Faction}
        mission_name, mtype, loc, mods = generate_mission(config, i, active_counts)
        mission_type_counts[mtype.family] += 1

        orders: dict[Faction, FactionOrder] = {}
        for idx_f, f in enumerate(Faction):
            plan = decide_order(rng, f, states[f])
            cmd = plan["command"]
            spent = plan["spent"]
            items = plan["items"]
            sacrifice_bonus = plan["sacrifice_bonus"]
            rituals = plan["rituals"]
            if cmd == "разведка":
                orders[f] = FactionOrder(f, "intel", order_global_at=idx_f, spent=spent, items=items,
                                         participants={f"u_{f.value}_{i}"}, sacrifice_bonus=sacrifice_bonus, rituals=rituals)
                stats[f]["intel"] += 1
                continue
            target = {"атака": "attack", "оборона": "defense", "саботаж": "sabotage"}[cmd]
            orders[f] = FactionOrder(f, target, order_global_at=idx_f, spent=spent, items=items,
                                     participants={f"u_{f.value}_{i}"}, sacrifice_bonus=sacrifice_bonus, rituals=rituals)
            stats[f]["orders"] += 1

        res = resolve_mission(
            mission_name=mission_name,
            location=loc[2],
            mtype=mtype,
            mods=mods,
            orders=orders,
            states=states,
            config=config,
        )

        # apply loot similar to cycle
        for f in Faction:
            gain = dict(res.loot.get(f, {}))
            items = orders[f].items if f in orders else []
            prev_status = states[f].status or ""
            if sum(gain.values()) > 0:
                profile = {Faction.A: "ore", Faction.B: "fuel", Faction.C: "seals", Faction.D: "samples"}.get(f)
                if profile:
                    gain[profile] = gain.get(profile, 0) + 1
                if f == Faction.A:
                    gain["fuel"] = max(0, gain.get("fuel", 0) - 1)
                if "протокол оптимизации" in items:
                    for k in ("ore", "fuel", "seals", "samples"):
                        gain[k] = gain.get(k, 0) + 2
                if "-10% добыча" in prev_status:
                    for k in list(gain.keys()):
                        gain[k] = max(0, round(gain[k] * 0.9))
                elif "-5% добыча" in prev_status:
                    for k in list(gain.keys()):
                        gain[k] = max(0, round(gain[k] * 0.95))
            stats[f]["loot_sum"] += sum(gain.values())
            stats[f]["impact_sum"] += res.impact.get(f, 0)
            states[f].status = res.status_delta.get(f)
            sd = (res.status_delta.get(f) or "")
            if sd.startswith('+') or sd.startswith('Порча: +10'):
                stats[f]["wins"] += 1

    # alerts (relative dominance by mission wins share among factions)
    total_wins = sum(stats[f]["wins"] for f in Faction) or 1
    for f in Faction:
        share = stats[f]["wins"] / total_wins * 100
        if share > 55:
            alerts.append(f"{FACTION_NAMES[f]} доминирует: доля побед {share:.1f}%")
        if share < 10:
            alerts.append(f"{FACTION_NAMES[f]} слишком слаба: доля побед {share:.1f}%")
    # also report positive-outcome rate for info
    for f in Faction:
        rate = stats[f]["wins"] / n * 100
        # no alert, just info in report


    report = {
        "missions": n,
        "mission_types": dict(mission_type_counts),
        "factions": {
            FACTION_NAMES[f]: {
                "wins": stats[f]["wins"],
                "win_rate_pct": round(stats[f]["wins"] / n * 100, 2),
                "avg_impact": round(stats[f]["impact_sum"] / n, 2),
                "avg_loot": round(stats[f]["loot_sum"] / n, 2),
                "orders": stats[f]["orders"],
                "intel": stats[f]["intel"],
            }
            for f in Faction
        },
        "alerts": alerts,
    }
    return report, alerts


def write_csv(report: dict, path: str = "balance_report.csv") -> None:
    rows = []
    for name, data in report["factions"].items():
        row = {"faction": name}
        row.update(data)
        rows.append(row)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    report, alerts = simulate(n=1000, seed=1337)
    write_csv(report)
    print("=== Balance sim (1000 missions, 4 factions) ===")
    for name, data in report["factions"].items():
        print(f"{name}: wins={data['wins']} ({data['win_rate_pct']}%), avg_impact={data['avg_impact']}, avg_loot={data['avg_loot']}")
    if alerts:
        print("ALERTS:")
        for a in alerts:
            print(" -", a)
    else:
        print("ALERTS: none")


if __name__ == "__main__":
    main()

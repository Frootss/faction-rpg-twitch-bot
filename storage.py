"""Хранилище состояния: Protocol + SQLite-реализация (с возможностью для Postgres)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Protocol

from models import Faction, FactionState, Player, Resources


class Repository(Protocol):
    def get_player(self, nick: str) -> Player | None: ...
    def ensure_player(self, nick: str, *, now: float | None = None) -> Player: ...
    def set_player_faction(self, nick: str, faction: Faction) -> None: ...
    def get_switch_state(self, nick: str) -> tuple[bool, float | None]: ...
    def grant_switch_right(self, nick: str, until_ts: float) -> None: ...
    def consume_switch_right(self, nick: str) -> None: ...
    def get_faction_state(self, faction: Faction) -> FactionState: ...
    def is_stopped(self) -> bool: ...
    def set_stopped(self, stopped: bool) -> None: ...
    def update_faction(self, faction: Faction, *, resources: Resources | None = None, arsenal: list[str] | None = None, status: str | None = None, clear_status: bool = False, impact_delta: int = 0, reputation_delta: int = 0, stream_wins_delta: int = 0, stream_activity_delta: int = 0, intel_reserve: int | None = None, intel_reserve_delta: int = 0) -> None: ...
    def save_mission_result(self, payload: str) -> None: ...
    def last_mission_result(self) -> str | None: ...
    def get_meta(self, key: str, default: str = "") -> str: ...
    def set_meta(self, key: str, value: str) -> None: ...
    def is_first_stream_done(self) -> bool: ...
    def set_first_stream_done(self, done: bool) -> None: ...
    def reset_xp_stream(self) -> None: ...
    def mark_greeted(self, nick: str) -> None: ...
    def award_xp(self, nick: str, base_xp: int, *, now: float, multiplier: float = 1.0, stream_cap: int = 200, hour_cap: int = 80, message_cooldown_sec: float = 90.0, kind: str = "generic") -> int: ...
    def record_participation(self, nick: str) -> None: ...
    def record_win(self, nick: str) -> None: ...
    def record_intel(self, nick: str) -> None: ...
    def set_last_xp_multiplier(self, nick: str, multiplier: float) -> None: ...
    def get_last_xp_multiplier(self, nick: str) -> float: ...
    def top_by_title_xp(self, limit: int = 3) -> list[Player]: ...
    def reset_stream_counters(self) -> None: ...
    def snapshot(self) -> dict: ...
    # Каналы и история миссий (админ-панель)
    def list_channels(self) -> list[dict]: ...
    def get_channel(self, name: str) -> dict | None: ...
    def add_channel(self, name: str, *, active: bool = False, status: str = "disconnected", added_at: float | None = None) -> bool: ...
    def remove_channel(self, name: str) -> bool: ...
    def activate_channel(self, name: str) -> bool: ...
    def get_active_channel(self) -> str | None: ...
    def update_channel_status(self, name: str, status: str) -> None: ...
    def recent_mission_results(self, limit: int = 10) -> list[dict]: ...
    def top_by_xp(self, limit: int = 5) -> list[Player]: ...


class SQLiteRepository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS players (
                    nick TEXT PRIMARY KEY,
                    faction TEXT REFERENCES factions(faction),
                    has_switched INTEGER NOT NULL DEFAULT 0,
                    switch_right_until REAL,
                    xp INTEGER NOT NULL DEFAULT 0,
                    level INTEGER NOT NULL DEFAULT 1,
                    xp_this_stream INTEGER NOT NULL DEFAULT 0,
                    xp_hour_earned INTEGER NOT NULL DEFAULT 0,
                    xp_hour_started_at REAL NOT NULL DEFAULT 0,
                    last_xp_message_at REAL NOT NULL DEFAULT 0,
                    first_message_awarded INTEGER NOT NULL DEFAULT 0,
                    missions_participated INTEGER NOT NULL DEFAULT 0,
                    missions_won INTEGER NOT NULL DEFAULT 0,
                    intel_used INTEGER NOT NULL DEFAULT 0,
                    first_seen REAL,
                    greeted INTEGER NOT NULL DEFAULT 0,
                    last_xp_multiplier REAL NOT NULL DEFAULT 1.0
                );
                CREATE TABLE IF NOT EXISTS factions (
                    faction TEXT PRIMARY KEY,
                    ore INTEGER NOT NULL DEFAULT 0,
                    fuel INTEGER NOT NULL DEFAULT 0,
                    seals INTEGER NOT NULL DEFAULT 0,
                    samples INTEGER NOT NULL DEFAULT 0,
                    arsenal TEXT NOT NULL DEFAULT '[]',
                    status TEXT,
                    intel_reserve INTEGER NOT NULL DEFAULT 0,
                    stream_impact INTEGER NOT NULL DEFAULT 0,
                    reputation INTEGER NOT NULL DEFAULT 0,
                    stream_wins INTEGER NOT NULL DEFAULT 0,
                    stream_activity INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mission_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS channels (
                    name TEXT PRIMARY KEY,
                    is_active INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'disconnected',
                    added_at REAL NOT NULL DEFAULT 0
                );
                """
            )
            cols = {row[1] for row in self._conn.execute("PRAGMA table_info(players)")}
            for name, ddl in [
                ("has_switched", "ALTER TABLE players ADD COLUMN has_switched INTEGER NOT NULL DEFAULT 0"),
                ("switch_right_until", "ALTER TABLE players ADD COLUMN switch_right_until REAL"),
                ("xp", "ALTER TABLE players ADD COLUMN xp INTEGER NOT NULL DEFAULT 0"),
                ("level", "ALTER TABLE players ADD COLUMN level INTEGER NOT NULL DEFAULT 1"),
                ("xp_this_stream", "ALTER TABLE players ADD COLUMN xp_this_stream INTEGER NOT NULL DEFAULT 0"),
                ("xp_hour_earned", "ALTER TABLE players ADD COLUMN xp_hour_earned INTEGER NOT NULL DEFAULT 0"),
                ("xp_hour_started_at", "ALTER TABLE players ADD COLUMN xp_hour_started_at REAL NOT NULL DEFAULT 0"),
                ("last_xp_message_at", "ALTER TABLE players ADD COLUMN last_xp_message_at REAL NOT NULL DEFAULT 0"),
                ("first_message_awarded", "ALTER TABLE players ADD COLUMN first_message_awarded INTEGER NOT NULL DEFAULT 0"),
                ("missions_participated", "ALTER TABLE players ADD COLUMN missions_participated INTEGER NOT NULL DEFAULT 0"),
                ("missions_won", "ALTER TABLE players ADD COLUMN missions_won INTEGER NOT NULL DEFAULT 0"),
                ("intel_used", "ALTER TABLE players ADD COLUMN intel_used INTEGER NOT NULL DEFAULT 0"),
                ("first_seen", "ALTER TABLE players ADD COLUMN first_seen REAL"),
                ("greeted", "ALTER TABLE players ADD COLUMN greeted INTEGER NOT NULL DEFAULT 0"),
                ("last_xp_multiplier", "ALTER TABLE players ADD COLUMN last_xp_multiplier REAL NOT NULL DEFAULT 1.0"),
            ]:
                if name not in cols:
                    self._conn.execute(ddl)
            fcols = {row[1] for row in self._conn.execute("PRAGMA table_info(factions)")}
            for name, ddl in [
                ("intel_reserve", "ALTER TABLE factions ADD COLUMN intel_reserve INTEGER NOT NULL DEFAULT 0"),
                ("stream_impact", "ALTER TABLE factions ADD COLUMN stream_impact INTEGER NOT NULL DEFAULT 0"),
                ("reputation", "ALTER TABLE factions ADD COLUMN reputation INTEGER NOT NULL DEFAULT 0"),
                ("stream_wins", "ALTER TABLE factions ADD COLUMN stream_wins INTEGER NOT NULL DEFAULT 0"),
                ("stream_activity", "ALTER TABLE factions ADD COLUMN stream_activity INTEGER NOT NULL DEFAULT 0"),
            ]:
                if name not in fcols:
                    self._conn.execute(ddl)
            for faction in Faction:
                self._conn.execute("INSERT OR IGNORE INTO factions (faction) VALUES (?)", (faction.value,))
            self._conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('stopped', '0')")
            self._conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('first_stream_done', '0')")

    def _row_to_player(self, row) -> Player:
        return Player(
            nick=row["nick"],
            faction=Faction(row["faction"]) if row["faction"] else None,
            xp=row["xp"],
            level=row["level"],
            xp_this_stream=row["xp_this_stream"],
            xp_hour_earned=row["xp_hour_earned"],
            xp_hour_started_at=row["xp_hour_started_at"],
            last_xp_message_at=row["last_xp_message_at"],
            first_message_awarded=bool(row["first_message_awarded"]),
            missions_participated=row["missions_participated"],
            missions_won=row["missions_won"],
            intel_used=row["intel_used"],
            first_seen=row["first_seen"],
            greeted=bool(row["greeted"]),
            last_xp_multiplier=float(row["last_xp_multiplier"] if row["last_xp_multiplier"] is not None else 1.0),
        )

    def get_player(self, nick: str) -> Player | None:
        row = self._conn.execute("SELECT * FROM players WHERE nick = ?", (nick.lower(),)).fetchone()
        if row is None:
            return None
        return self._row_to_player(row)

    def ensure_player(self, nick: str, *, now: float | None = None) -> Player:
        n = nick.lower()
        with self._conn:
            self._conn.execute("INSERT OR IGNORE INTO players (nick, first_seen) VALUES (?, ?)", (n, now))
            if now is not None:
                self._conn.execute("UPDATE players SET first_seen = COALESCE(first_seen, ?) WHERE nick = ?", (now, n))
        return self.get_player(n)  # type: ignore[return-value]

    def set_player_faction(self, nick: str, faction: Faction) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO players (nick, faction) VALUES (?, ?) "
                "ON CONFLICT(nick) DO UPDATE SET faction = excluded.faction",
                (nick.lower(), faction.value),
            )

    def get_switch_state(self, nick: str) -> tuple[bool, float | None]:
        row = self._conn.execute("SELECT has_switched, switch_right_until FROM players WHERE nick = ?", (nick.lower(),)).fetchone()
        if row is None:
            return False, None
        return bool(row["has_switched"]), row["switch_right_until"]

    def grant_switch_right(self, nick: str, until_ts: float) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO players (nick, faction, switch_right_until) VALUES (?, NULL, ?) "
                "ON CONFLICT(nick) DO UPDATE SET switch_right_until = excluded.switch_right_until",
                (nick.lower(), until_ts),
            )

    def consume_switch_right(self, nick: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE players SET has_switched = 1, switch_right_until = NULL WHERE nick = ?", (nick.lower(),))

    def get_faction_state(self, faction: Faction) -> FactionState:
        row = self._conn.execute("SELECT * FROM factions WHERE faction = ?", (faction.value,)).fetchone()
        return FactionState(
            faction=faction,
            resources=Resources(ore=row["ore"], fuel=row["fuel"], seals=row["seals"], samples=row["samples"]),
            arsenal=json.loads(row["arsenal"]),
            status=row["status"],
            intel_reserve=row["intel_reserve"],
            stream_impact=row["stream_impact"],
            stream_wins=row["stream_wins"],
            stream_activity=row["stream_activity"],
            reputation=row["reputation"],
        )

    def update_faction(
        self,
        faction: Faction,
        *,
        resources: Resources | None = None,
        arsenal: list[str] | None = None,
        status: str | None = None,
        clear_status: bool = False,
        impact_delta: int = 0,
        reputation_delta: int = 0,
        stream_wins_delta: int = 0,
        stream_activity_delta: int = 0,
        intel_reserve: int | None = None,
        intel_reserve_delta: int = 0,
    ) -> None:
        sets: list[str] = []
        params: list = []
        if resources is not None:
            sets += ["ore = ?", "fuel = ?", "seals = ?", "samples = ?"]
            params += [resources.ore, resources.fuel, resources.seals, resources.samples]
        if arsenal is not None:
            sets.append("arsenal = ?")
            params.append(json.dumps(arsenal, ensure_ascii=False))
        if clear_status:
            sets.append("status = NULL")
        elif status is not None:
            sets.append("status = ?")
            params.append(status)
        if intel_reserve is not None:
            sets.append("intel_reserve = ?")
            params.append(max(0, intel_reserve))
        if intel_reserve_delta:
            sets.append("intel_reserve = MAX(0, intel_reserve + ?)")
            params.append(intel_reserve_delta)
        if impact_delta:
            sets.append("stream_impact = stream_impact + ?")
            params.append(impact_delta)
        if reputation_delta:
            sets.append("reputation = reputation + ?")
            params.append(reputation_delta)
        if stream_wins_delta:
            sets.append("stream_wins = stream_wins + ?")
            params.append(stream_wins_delta)
        if stream_activity_delta:
            sets.append("stream_activity = stream_activity + ?")
            params.append(stream_activity_delta)
        if not sets:
            return
        params.append(faction.value)
        with self._conn:
            self._conn.execute(f"UPDATE factions SET {', '.join(sets)} WHERE faction = ?", params)

    def reset_stream_counters(self) -> None:
        with self._conn:
            self._conn.execute("UPDATE factions SET stream_impact = 0, stream_wins = 0, stream_activity = 0")

    def save_mission_result(self, payload: str) -> None:
        with self._conn:
            self._conn.execute("INSERT INTO mission_results (payload) VALUES (?)", (payload,))

    def last_mission_result(self) -> str | None:
        row = self._conn.execute("SELECT payload FROM mission_results ORDER BY id DESC LIMIT 1").fetchone()
        return row["payload"] if row else None

    def recent_mission_results(self, limit: int = 10) -> list[dict]:
        import json as _json
        limit = max(1, min(int(limit), 100))
        rows = self._conn.execute(
            "SELECT id, payload, created_at FROM mission_results ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out: list[dict] = []
        for row in rows:
            try:
                payload = _json.loads(row["payload"])
            except Exception:
                payload = {}
            impact: dict[str, int] = {}
            for line in payload.get("lines", []) if isinstance(payload, dict) else []:
                try:
                    impact[str(line.get("faction"))] = int(line.get("total", 0))
                except Exception:
                    pass
            out.append({
                "id": row["id"],
                "created_at": row["created_at"],
                "mission_name": payload.get("mission_name", "") if isinstance(payload, dict) else "",
                "mission_type": payload.get("mission_type", "") if isinstance(payload, dict) else "",
                "verdict": payload.get("verdict", "") if isinstance(payload, dict) else "",
                "winner": payload.get("winner") if isinstance(payload, dict) else None,
                "impact": impact,
                "payload": payload,
            })
        return out

    # --- Каналы (Этап 8: управление каналами) ---
    @staticmethod
    def _norm_channel(name: str) -> str:
        return str(name or "").strip().lstrip("#").lower()

    @staticmethod
    def _row_to_channel(row) -> dict:
        return {
            "name": row["name"],
            "is_active": bool(row["is_active"]),
            "status": row["status"] or "disconnected",
            "added_at": row["added_at"],
        }

    def list_channels(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM channels ORDER BY is_active DESC, added_at ASC, name ASC"
        ).fetchall()
        return [self._row_to_channel(r) for r in rows]

    def get_channel(self, name: str) -> dict | None:
        n = self._norm_channel(name)
        if not n:
            return None
        row = self._conn.execute("SELECT * FROM channels WHERE name = ?", (n,)).fetchone()
        return self._row_to_channel(row) if row else None

    def add_channel(self, name: str, *, active: bool = False, status: str = "disconnected", added_at: float | None = None) -> bool:
        n = self._norm_channel(name)
        if not n:
            return False
        existing = self.get_channel(n)
        if existing is not None:
            return False
        import time as _time
        ts = float(added_at if added_at is not None else _time.time())
        with self._conn:
            if active:
                self._conn.execute("UPDATE channels SET is_active = 0")
            self._conn.execute(
                "INSERT INTO channels (name, is_active, status, added_at) VALUES (?, ?, ?, ?)",
                (n, 1 if active else 0, status or "disconnected", ts),
            )
        return True

    def remove_channel(self, name: str) -> bool:
        n = self._norm_channel(name)
        if not n:
            return False
        with self._conn:
            cur = self._conn.execute("DELETE FROM channels WHERE name = ? AND is_active = 0", (n,))
            return cur.rowcount > 0

    def activate_channel(self, name: str) -> bool:
        n = self._norm_channel(name)
        if not n or self.get_channel(n) is None:
            return False
        with self._conn:
            self._conn.execute("UPDATE channels SET is_active = 0 WHERE name <> ?", (n,))
            self._conn.execute("UPDATE channels SET is_active = 1 WHERE name = ?", (n,))
        return True

    def get_active_channel(self) -> str | None:
        row = self._conn.execute("SELECT name FROM channels WHERE is_active = 1 ORDER BY added_at ASC LIMIT 1").fetchone()
        return row["name"] if row else None

    def update_channel_status(self, name: str, status: str) -> None:
        n = self._norm_channel(name)
        if not n:
            return
        with self._conn:
            self._conn.execute("UPDATE channels SET status = ? WHERE name = ?", (status, n))

    def is_stopped(self) -> bool:
        row = self._conn.execute("SELECT value FROM meta WHERE key = 'stopped'").fetchone()
        return row is not None and row["value"] == "1"

    def set_stopped(self, stopped: bool) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO meta (key, value) VALUES ('stopped', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("1" if stopped else "0",),
            )

    def get_meta(self, key: str, default: str = "") -> str:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else default

    def set_meta(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def is_first_stream_done(self) -> bool:
        return self.get_meta("first_stream_done", "0") == "1"

    def set_first_stream_done(self, done: bool) -> None:
        self.set_meta("first_stream_done", "1" if done else "0")

    def reset_xp_stream(self) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE players SET xp_this_stream = 0, first_message_awarded = 0, xp_hour_earned = 0, xp_hour_started_at = 0, last_xp_message_at = 0"
            )

    def mark_greeted(self, nick: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE players SET greeted = 1 WHERE nick = ?", (nick.lower(),))

    def award_xp(
        self,
        nick: str,
        base_xp: int,
        *,
        now: float,
        multiplier: float = 1.0,
        stream_cap: int = 200,
        hour_cap: int = 80,
        message_cooldown_sec: float = 90.0,
        kind: str = "generic",
    ) -> int:
        n = nick.lower()
        self.ensure_player(n, now=now)
        row = self._conn.execute("SELECT * FROM players WHERE nick = ?", (n,)).fetchone()
        if row is None:
            return 0
        xp = int(row["xp"])
        xp_this_stream = int(row["xp_this_stream"])
        xp_hour_earned = int(row["xp_hour_earned"])
        xp_hour_started_at = float(row["xp_hour_started_at"] or 0.0)
        last_xp_message_at = float(row["last_xp_message_at"] or 0.0)
        first_message_awarded = bool(row["first_message_awarded"])

        if kind == "first_message":
            if first_message_awarded:
                return 0
            first_message_awarded = True
        elif kind == "message":
            if now - last_xp_message_at < message_cooldown_sec:
                return 0
            if xp_hour_started_at <= 0 or (now - xp_hour_started_at) >= 3600:
                xp_hour_started_at = now
                xp_hour_earned = 0
            if xp_hour_earned >= hour_cap:
                return 0

        if xp_this_stream >= stream_cap:
            if kind == "first_message":
                with self._conn:
                    self._conn.execute("UPDATE players SET first_message_awarded = 1 WHERE nick = ?", (n,))
            return 0

        amount = int(base_xp * multiplier)
        if amount <= 0:
            return 0
        amount = min(amount, stream_cap - xp_this_stream)
        if kind == "message":
            amount = min(amount, hour_cap - xp_hour_earned)
            if amount <= 0:
                with self._conn:
                    self._conn.execute("UPDATE players SET last_xp_multiplier = ? WHERE nick = ?", (float(multiplier), n))
                return 0
            xp_hour_earned += amount
            last_xp_message_at = now

        xp_this_stream += amount
        xp += amount
        level = max(1, xp // 500 + 1)
        with self._conn:
            self._conn.execute(
                """
                UPDATE players
                SET xp = ?, level = ?, xp_this_stream = ?, xp_hour_earned = ?, xp_hour_started_at = ?,
                    last_xp_message_at = ?, first_message_awarded = ?, last_xp_multiplier = ?
                WHERE nick = ?
                """,
                (xp, level, xp_this_stream, xp_hour_earned, xp_hour_started_at, last_xp_message_at, 1 if first_message_awarded else 0, float(multiplier), n),
            )
        return amount

    def record_participation(self, nick: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE players SET missions_participated = missions_participated + 1 WHERE nick = ?", (nick.lower(),))

    def record_win(self, nick: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE players SET missions_won = missions_won + 1 WHERE nick = ?", (nick.lower(),))

    def record_intel(self, nick: str) -> None:
        with self._conn:
            self._conn.execute("UPDATE players SET intel_used = intel_used + 1 WHERE nick = ?", (nick.lower(),))

    def set_last_xp_multiplier(self, nick: str, multiplier: float) -> None:
        with self._conn:
            self._conn.execute("UPDATE players SET last_xp_multiplier = ? WHERE nick = ?", (float(multiplier), nick.lower()))

    def get_last_xp_multiplier(self, nick: str) -> float:
        row = self._conn.execute("SELECT last_xp_multiplier FROM players WHERE nick = ?", (nick.lower(),)).fetchone()
        if row is None or row["last_xp_multiplier"] is None:
            return 1.0
        return float(row["last_xp_multiplier"])

    def top_by_title_xp(self, limit: int = 3) -> list[Player]:
        rows = self._conn.execute("SELECT * FROM players").fetchall()
        players = [self._row_to_player(r) for r in rows]
        title_rank = {"Новичок": 0, "Ветеран": 1, "Легионер": 2, "Легенда": 3}
        def key(p: Player):
            from models import compute_title
            t = compute_title(p.missions_participated, p.missions_won, p.intel_used)
            return (title_rank.get(t, 0), p.xp, p.missions_won, p.missions_participated)
        players.sort(key=key, reverse=True)
        return players[:limit]

    def top_by_xp(self, limit: int = 5) -> list[Player]:
        rows = self._conn.execute(
            "SELECT * FROM players ORDER BY xp DESC, missions_won DESC, nick ASC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
        return [self._row_to_player(r) for r in rows]

    def snapshot(self) -> dict:
        players = [dict(row) for row in self._conn.execute("SELECT * FROM players ORDER BY nick")]
        factions = {
            f.value: {
                **{k: row[k] for k in ("ore", "fuel", "seals", "samples", "status", "intel_reserve", "stream_impact", "reputation", "stream_wins", "stream_activity")},
                "arsenal": json.loads(row["arsenal"]),
            }
            for f in Faction
            for row in [self._conn.execute("SELECT * FROM factions WHERE faction = ?", (f.value,)).fetchone()]
        }
        return {"stopped": self.is_stopped(), "players": players, "factions": factions}

    def write_snapshot(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.snapshot(), ensure_ascii=False, indent=2), encoding="utf-8")

    def close(self) -> None:
        self._conn.close()

"""Админ-панель (Этап 8): FastAPI + Jinja2 + локальный CSS и Alpine.js (Dark Professional Dashboard)."""

from __future__ import annotations

import asyncio
import hmac
import logging
import re
import time
from collections import deque
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config import Config
from models import Faction, FACTION_NAMES, Message, compute_level, compute_title
from storage import Repository

log = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self) -> None:
        self.events: dict[str, deque[float]] = {}

    def allow(self, key: str, limit: int, window_sec: float = 60.0) -> bool:
        now = time.monotonic()
        q = self.events.setdefault(key, deque())
        while q and now - q[0] > window_sec:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def _tail_log(path: str, limit: int = 200) -> list[str]:
    p = Path(path)
    if not p.exists():
        return []
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    return lines[-limit:]


CHANNEL_NAME_RE = re.compile(r"^[a-z0-9_]{3,25}$")


def create_admin_app(config: Config, repo: Repository, orch: Any) -> FastAPI:
    app = FastAPI(title="RPG Bot Admin", docs_url=None, redoc_url=None)
    templates = Jinja2Templates(directory=str(Path(__file__).parent / "web_templates"))
    static_dir = Path(__file__).parent / "web_templates" / "glass"
    if static_dir.is_dir():
        app.mount("/admin/static", StaticFiles(directory=str(static_dir)), name="admin-static")
    limiter = RateLimiter()

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def check_rate(request: Request, authed: bool) -> None:
        limit = config.admin_rate_limit_auth if authed else config.admin_rate_limit_anon
        key = f"{'auth' if authed else 'anon'}:{client_ip(request)}"
        if not limiter.allow(key, limit):
            raise HTTPException(status_code=429, detail="rate limit")

    def is_authed(request: Request) -> bool:
        """Верно ли, что GET-запрос несёт действующий ADMIN_TOKEN (для лимита 120/мин)."""
        token = (config.admin_token or "").strip()
        hdr = (request.headers.get("x-admin-token") or "").strip()
        return len(token) >= 32 and bool(hdr) and hmac.compare_digest(hdr, token)

    def require_token(request: Request, x_admin_token: str | None = Header(default=None)) -> None:
        check_rate(request, authed=bool(x_admin_token))
        token = (config.admin_token or "").strip()
        if len(token) < 32:
            raise HTTPException(status_code=503, detail="ADMIN_TOKEN not configured")
        if not x_admin_token or x_admin_token != token:
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_page(request: Request):
        check_rate(request, authed=False)
        return templates.TemplateResponse(request, "admin.html")

    @app.get("/admin/api/state")
    async def state(request: Request):
        check_rate(request, authed=is_authed(request))
        factions = []
        # Все фракции из доменной модели (A, B, C, D) — единый расчёт показателей.
        for f in Faction:
            st = repo.get_faction_state(f)
            factions.append({
                "id": f.value,
                "name": FACTION_NAMES[f],
                "resources": {"ore": st.resources.ore, "fuel": st.resources.fuel, "seals": st.resources.seals, "samples": st.resources.samples},
                "arsenal": st.arsenal,
                "status": st.status or "нет",
                "intel_reserve": st.intel_reserve,
                "stream_impact": st.stream_impact,
                "stream_wins": st.stream_wins,
                "reputation": st.reputation,
            })
        mission = orch.get_mission_state()
        def player_payload(p) -> dict:
            return {
                "nick": p.nick,
                "title": compute_title(p.missions_participated, p.missions_won, p.intel_used),
                "level": compute_level(p.xp),
                "xp": p.xp,
                "missions_participated": p.missions_participated,
                "missions_won": p.missions_won,
                "intel_used": p.intel_used,
            }

        top = [player_payload(p) for p in repo.top_by_title_xp(limit=5)]
        xp_top = [player_payload(p) for p in repo.top_by_xp(limit=5)] if hasattr(repo, "top_by_xp") else top
        return {
            "stopped": orch.stopped,
            "first_stream_done": repo.is_first_stream_done(),
            "factions": factions,
            "mission": mission,
            "top_players": top,
            "channel": getattr(orch, "active_channel", "") or getattr(orch.config, "channel", ""),
            "irc_status": getattr(orch, "irc_status", "disconnected"),
            "online": int(getattr(orch, "online_count", 0)),
            "events": orch.recent_events(limit=10) if hasattr(orch, "recent_events") else [],
            "xp_top": xp_top,
            "mission_history": repo.recent_mission_results(limit=10),
            "channels": repo.list_channels(),
            "settings": orch.get_settings() if hasattr(orch, "get_settings") else {},
            "config": orch.get_settings() if hasattr(orch, "get_settings") else {
                "spam_preset": config.spam_preset,
                "spam_score_threshold": config.spam_score_threshold,
                "xp_stream_cap": config.xp_stream_cap,
            },
        }

    @app.get("/admin/api/logs")
    async def logs(request: Request, limit: int = 200, level: str = ""):
        check_rate(request, authed=is_authed(request))
        limit = max(1, min(limit, 500))
        lvl = (level or "").strip().upper()
        if not lvl:
            return {"lines": _tail_log("bot.log", limit=limit), "level": ""}
        if lvl not in ("INFO", "WARNING", "ERROR"):
            raise HTTPException(status_code=400, detail="level must be INFO|WARNING|ERROR")
        all_lines = _tail_log("bot.log", limit=2000)
        matched = [ln for ln in all_lines if f" {lvl} " in ln]
        return {"lines": matched[-limit:], "level": lvl}

    @app.get("/admin/api/settings")
    async def get_settings(request: Request):
        check_rate(request, authed=is_authed(request))
        return {"settings": orch.get_settings() if hasattr(orch, "get_settings") else {}}

    @app.post("/admin/api/settings")
    async def post_settings(request: Request, _: None = Depends(require_token)):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="invalid json")
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="settings must be an object")
        # Допускаем как {"key": value}, так и {"settings": {...}}
        if isinstance(body.get("settings"), dict):
            body = body["settings"]
        try:
            updated = orch.update_settings(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        log.info("ADMIN settings updated by %s: %s", client_ip(request), list(body.keys()))
        return {"ok": True, "settings": updated}

    @app.get("/admin/api/events")
    async def get_events(request: Request, limit: int = 10):
        check_rate(request, authed=is_authed(request))
        limit = max(1, min(limit, 50))
        return {"events": orch.recent_events(limit=limit) if hasattr(orch, "recent_events") else []}

    @app.post("/admin/api/mission/breakdown")
    async def last_breakdown(request: Request, _: None = Depends(require_token)):
        payload = repo.last_mission_result()
        if not payload:
            return {"ok": True, "text": "Пока нет завершённых миссий."}
        try:
            from cycle import MissionCycle
            text = MissionCycle.format_breakdown(payload)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"breakdown failed: {exc}")
        return {"ok": True, "text": text}

    @app.get("/admin/api/channels")
    async def get_channels(request: Request):
        check_rate(request, authed=is_authed(request))
        return {
            "channels": repo.list_channels(),
            "active": getattr(orch, "active_channel", "") or "",
            "irc_status": getattr(orch, "irc_status", "disconnected"),
        }

    @app.post("/admin/api/channels/add")
    async def add_channel(request: Request, _: None = Depends(require_token)):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="invalid json")
        name = str(body.get("name", "")).strip().lstrip("#").lower()
        if not CHANNEL_NAME_RE.match(name):
            raise HTTPException(status_code=400, detail="invalid channel name (3-25 letters/digits/_)")
        if not repo.add_channel(name, active=False, status="disconnected"):
            raise HTTPException(status_code=409, detail="channel already exists")
        log.info("ADMIN channel added %s by %s", name, client_ip(request))
        return {"ok": True, "channel": repo.get_channel(name), "channels": repo.list_channels()}

    @app.post("/admin/api/channels/activate")
    async def activate_channel(request: Request, _: None = Depends(require_token)):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="invalid json")
        name = str(body.get("name", "")).strip().lstrip("#").lower()
        if not name or repo.get_channel(name) is None:
            raise HTTPException(status_code=404, detail="channel not found")
        try:
            result = await orch.activate_channel(name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        log.info("ADMIN channel activate %s by %s", name, client_ip(request))
        return {"ok": True, **result, "active": getattr(orch, "active_channel", name)}

    @app.post("/admin/api/channels/stop")
    async def stop_channel(request: Request, _: None = Depends(require_token)):
        try:
            body = await request.json()
        except Exception:
            body = {}
        name = str(body.get("name", "")).strip().lstrip("#").lower() or None
        try:
            result = await orch.stop_channel(name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        log.info("ADMIN channel stop %s by %s", name or "active", client_ip(request))
        return {"ok": True, **result, "channels": repo.list_channels()}

    @app.post("/admin/api/channels/remove")
    async def remove_channel(request: Request, _: None = Depends(require_token)):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="invalid json")
        name = str(body.get("name", "")).strip().lstrip("#").lower()
        ch = repo.get_channel(name)
        if ch is None:
            raise HTTPException(status_code=404, detail="channel not found")
        if ch.get("is_active"):
            raise HTTPException(status_code=400, detail="cannot remove active channel")
        if not repo.remove_channel(name):
            raise HTTPException(status_code=400, detail="cannot remove channel")
        log.info("ADMIN channel removed %s by %s", name, client_ip(request))
        return {"ok": True, "channels": repo.list_channels()}

    @app.post("/admin/api/stop")
    async def api_stop(request: Request, _: None = Depends(require_token)):
        msg = Message(nick="admin_panel", text="!стоп", tags={"badges": "broadcaster/1"})
        await orch.handle_message(msg)
        log.info("ADMIN stop by token from %s", client_ip(request))
        return {"ok": True, "stopped": orch.stopped}

    @app.post("/admin/api/start")
    async def api_start(request: Request, _: None = Depends(require_token)):
        msg = Message(nick="admin_panel", text="!старт", tags={"badges": "broadcaster/1"})
        await orch.handle_message(msg)
        log.info("ADMIN start by token from %s", client_ip(request))
        return {"ok": True, "stopped": orch.stopped}

    @app.post("/admin/api/mission/force")
    async def mission_force(request: Request, _: None = Depends(require_token)):
        result = await orch.force_mission_start()
        log.info("ADMIN mission force by %s: %s", client_ip(request), result)
        return {"ok": True, "result": result}

    @app.post("/admin/api/phase/advance")
    async def phase_advance(request: Request, _: None = Depends(require_token)):
        result = await orch.force_phase_advance()
        log.info("ADMIN phase advance by %s: %s", client_ip(request), result)
        return {"ok": True, "result": result}

    @app.post("/admin/api/spam/preset")
    async def spam_preset(request: Request, _: None = Depends(require_token)):
        body = await request.json()
        preset = str(body.get("preset", "")).lower().strip()
        if preset not in ("soft", "medium", "hard"):
            raise HTTPException(status_code=400, detail="preset must be soft|medium|hard")
        orch.set_spam_preset(preset)
        log.info("ADMIN spam preset=%s by %s", preset, client_ip(request))
        return {"ok": True, "preset": preset}

    @app.post("/admin/api/simulate")
    async def simulate(request: Request, _: None = Depends(require_token)):
        body = await request.json()
        nick = str(body.get("nick", "viewer")).strip() or "viewer"
        text = str(body.get("text", "")).strip()
        if not text:
            raise HTTPException(status_code=400, detail="text required")
        tags = body.get("tags") or {}
        if not isinstance(tags, dict):
            tags = {}
        msg = Message(nick=nick, text=text, tags={str(k): str(v) for k, v in tags.items()})
        await orch.enqueue(msg)
        log.info("ADMIN simulate nick=%s text=%r from %s", nick, text[:80], client_ip(request))
        return {"ok": True, "queued": True}

    @app.post("/admin/api/faction/resources")
    async def set_resources(request: Request, _: None = Depends(require_token)):
        body = await request.json()
        f = str(body.get("faction", "")).upper().strip()
        if f not in ("A", "B", "C", "D"):
            raise HTTPException(status_code=400, detail="faction must be A/B/C/D")
        state = repo.get_faction_state(Faction(f))
        res = state.resources
        for k in ("ore", "fuel", "seals", "samples"):
            if k in body:
                setattr(res, k, max(0, int(body[k])))
        repo.update_faction(Faction(f), resources=res)
        log.info("ADMIN set resources faction=%s by %s", f, client_ip(request))
        return {"ok": True}

    @app.post("/admin/api/faction/clear_status")
    async def clear_status(request: Request, _: None = Depends(require_token)):
        body = await request.json()
        f = str(body.get("faction", "")).upper().strip()
        if f not in ("A", "B", "C", "D"):
            raise HTTPException(status_code=400, detail="faction must be A/B/C/D")
        repo.update_faction(Faction(f), clear_status=True)
        log.info("ADMIN clear status faction=%s by %s", f, client_ip(request))
        return {"ok": True}

    return app

"""Регрессионные сценарии: «зритель пишет X → бот отвечает Y» через реальный оркестратор.

Запуск: python regression.py
Кумулятивно: прогоняет все scenarios/stage*.py по порядку.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import pkgutil
import sys
import time
from dataclasses import dataclass, field

from config import Config
from models import Message
from orchestrator import Orchestrator
from storage import SQLiteRepository


@dataclass
class World:
    config: Config
    repo: SQLiteRepository
    sender: "CaptureSender"
    orch: Orchestrator
    now: float = field(default=0.0)
    clock: list[float] = field(default_factory=lambda: [1000.0])

    def advance(self, seconds: float) -> None:
        """Сдвигает логические часы; фазы цикла проверяются в orch.run()."""
        self.clock[0] += seconds
        self.now += seconds
        # Не даём таймеру тишины срабатывать в сценариях миссий.
        self.orch._idle_since = self.clock[0]

    async def say(self, nick: str, text: str, badges: str = "") -> list[str]:
        before = len(self.sender.sent)
        tags = {"badges": badges} if badges else {}
        await self.orch.handle_message(Message(nick, text, tags))
        await self.orch.cycle.tick()
        return self.sender.sent[before:]

    async def drain(self) -> None:
        await self.orch.cycle.tick()


class CaptureSender:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.blocked: int = 0

    async def send(self, text: str) -> None:
        self.sent.append(text)


async def run_stage(module) -> tuple[list[str], list[str]]:
    """Возвращает (pass_lines, fail_lines)."""
    passes: list[str] = []
    fails: list[str] = []
    funcs = [
        (name, obj)
        for name, obj in inspect.getmembers(module, inspect.isfunction)
        if name.startswith("scenario_")
    ]
    funcs.sort(key=lambda x: x[0])

    real_monotonic = time.monotonic
    real_time = time.time
    for name, fn in funcs:
        base = real_monotonic()
        clock = [base]
        time.monotonic = lambda: clock[0]
        time.time = lambda: clock[0]
        repo = SQLiteRepository(":memory:")
        repo.set_first_stream_done(True)  # стабильность старых сценариев; stage8_greeting переопределяет
        sender = CaptureSender()
        config = Config(
            first_mission_minutes=10, announce_before_minutes=2,
            order_window_minutes=5, resolution_minutes=20,
            result_minutes=5, intermission_minutes=6,
            deterministic_seed=1337,
        )
        orch = Orchestrator(config, repo, sender)
        world = World(config, repo, sender, orch, clock=clock)

        try:
            await fn(world)
            passes.append(name)
        except AssertionError as exc:
            fails.append(f"{name}: {exc}")
        except Exception as exc:
            fails.append(f"{name}: ИСКЛЮЧЕНИЕ {type(exc).__name__}: {exc}")
        finally:
            time.monotonic = real_monotonic
            time.time = real_time
            repo.close()
    return passes, fails


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import scenarios

    modules = [
        (info.name, importlib.import_module(f"scenarios.{info.name}"))
        for info in sorted(pkgutil.iter_modules(scenarios.__path__), key=lambda i: i.name)
    ]
    total_pass = 0
    total_fail: list[str] = []
    print("=== Регрессионный прогон ===")
    for name, mod in modules:
        passes, fails = asyncio.run(run_stage(mod))
        status = "PASS" if not fails else "FAIL"
        print(f"[{status}] {name}: {len(passes)} сценариев, {len(fails)} расхождений")
        for line in fails:
            print(f"    ✗ {line}")
        total_pass += len(passes)
        total_fail += [f"{name}.{line}" for line in fails]
    print(f"\nИтого: {total_pass} PASS, {len(total_fail)} FAIL")
    return 1 if total_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())

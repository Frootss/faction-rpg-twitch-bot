"""Локальный стресс-тест: 10-20 msg/sec через оркестратор.

Запуск: python stress_test.py
"""

from __future__ import annotations

import asyncio
import logging
import time

from config import Config
from models import Message
from orchestrator import Orchestrator
from storage import SQLiteRepository

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("stress")


class Sink:
    def __init__(self) -> None:
        self.count = 0

    async def send(self, text: str) -> None:
        self.count += 1


async def main(rate: int = 20, seconds: int = 10) -> None:
    cfg = Config(first_mission_minutes=10)
    repo = SQLiteRepository(":memory:")
    sink = Sink()
    orch = Orchestrator(cfg, repo, sink)

    runner = asyncio.create_task(orch.run())
    total = rate * seconds
    start = time.monotonic()
    for i in range(total):
        await orch.enqueue(Message(nick=f"user{i % 50}", text=f"hello {i % 7}"))
        # pacing
        target = start + (i + 1) / rate
        now = time.monotonic()
        if target > now:
            await asyncio.sleep(target - now)
        if i % rate == 0:
            q = orch._queue.qsize()
            log.info("progress=%d/%d queue=%d sent=%d", i, total, q, sink.count)
            assert q < 500, f"Очередь растёт: {q}"

    # drain
    deadline = time.monotonic() + 10
    while not orch._queue.empty() and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    elapsed = time.monotonic() - start
    log.info("done total=%d elapsed=%.1fs sent=%d queue=%d", total, elapsed, sink.count, orch._queue.qsize())
    assert orch._queue.empty(), f"Очередь не опустела: {orch._queue.qsize()}"
    runner.cancel()
    try:
        await runner
    except asyncio.CancelledError:
        pass
    repo.close()


if __name__ == "__main__":
    asyncio.run(main())

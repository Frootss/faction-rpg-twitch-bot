"""Точка входа: IRC → оркестратор."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from dataclasses import replace
from logging.handlers import RotatingFileHandler

from config import Config
from irc import IRCConnection
from models import Message
from orchestrator import Orchestrator
from storage import SQLiteRepository

log = logging.getLogger(__name__)


def setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    file_handler = RotatingFileHandler("bot.log", maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(fmt)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    root.handlers[:] = [file_handler, stream_handler]


setup_logging()


async def run_bot(config: Config) -> None:
    repo = SQLiteRepository(config.db_path)
    repo.reset_xp_stream()  # начало стрима
    # Каналы: активный канал хранится в БД; TWITCH_CHANNEL из .env — только fallback при первом запуске.
    if config.channel and not repo.list_channels():
        repo.add_channel(config.channel, active=True, status="disconnected", added_at=0.0)
    active = repo.get_active_channel()
    if active:
        config = replace(config, channel=active)
    irc = IRCConnection(config)
    orch = Orchestrator(config, repo, irc)
    runtime_config = orch.config

    async def on_message(msg: Message) -> None:
        await orch.enqueue(msg)

    irc.on_message = on_message

    # Админ-панель (опционально, если зависимости установлены).
    admin_server = None
    try:
        import uvicorn
        from admin import create_admin_app
        admin_app = create_admin_app(runtime_config, repo, orch)
        ucfg = uvicorn.Config(admin_app, host=runtime_config.admin_host, port=runtime_config.admin_port, log_level="info", loop="asyncio")
        admin_server = uvicorn.Server(ucfg)
        admin_task = asyncio.create_task(admin_server.serve(), name="admin")
        log.info("Админ-панель: http://%s:%s/admin", runtime_config.admin_host, runtime_config.admin_port)
    except Exception as e:
        log.warning("Админ-панель не запущена: %s", e)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    backoff = [1, 2, 4, 8, 16, 30]
    attempt = 0
    paused = False
    welcomed_channel: str | None = None

    async def channel_switcher(channel: str | None) -> None:
        """Вызывается оркестратором при переключении/остановке канала."""
        nonlocal runtime_config, paused, attempt
        if channel is None:
            paused = True
            orch.set_irc_status("disconnected")
            try:
                await irc.close()
            except Exception:
                pass
            return
        paused = False
        runtime_config = replace(runtime_config, channel=channel)
        # Синхронизируем настройки из оркестратора (могли измениться в панели).
        if getattr(orch, "config", None) is not None:
            runtime_config = replace(orch.config, channel=channel)
        attempt = 0
        try:
            await irc.close()
        except Exception:
            pass

    orch.set_channel_switcher(channel_switcher)

    async def connect_and_listen() -> None:
        nonlocal irc, runtime_config, paused, attempt, welcomed_channel
        while not stop_event.is_set():
            if paused:
                await asyncio.sleep(0.25)
                continue
            irc_channel = runtime_config.channel
            irc = IRCConnection(runtime_config)
            irc.on_message = on_message
            orch.sender = irc
            orch.set_irc_status("connecting")
            try:
                await irc.connect()
                try:
                    await asyncio.wait_for(irc._ready.wait(), timeout=15.0)
                except asyncio.TimeoutError:
                    raise RuntimeError("Таймаут авторизации на Twitch IRC (нет ответа 001)")
                if paused or stop_event.is_set():
                    await irc.close()
                    continue
                if irc_channel != runtime_config.channel:
                    await irc.close()
                    continue
                orch.set_irc_status("connected")
                if welcomed_channel != irc_channel:
                    await orch.welcome()
                    welcomed_channel = irc_channel
                else:
                    log.info("IRC переподключение успешно, состояние восстановлено (фаза/таймеры в памяти)")
                attempt = 0
                await irc.listen()
                # listen() вышел штатно (соединение закрыто) — переподключаемся или переключаем канал.
                if paused or stop_event.is_set():
                    continue
                if irc_channel != runtime_config.channel:
                    log.info("IRC: переключение канала %s -> %s", irc_channel, runtime_config.channel)
                    attempt = 0
                    continue
                raise ConnectionError("IRC соединение закрыто")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                try:
                    await irc.close()
                except Exception:
                    pass
                if paused or stop_event.is_set():
                    continue
                if irc_channel != runtime_config.channel:
                    # Канал сменили во время подключения/ошибки — сразу подключаемся к новому.
                    attempt = 0
                    continue
                attempt += 1
                delay = backoff[min(attempt - 1, len(backoff) - 1)]
                orch.set_irc_status("reconnecting")
                log.warning("IRC ошибка (%s). Попытка переподключения %d/10 через %d сек", exc, attempt, delay)
                if attempt >= 10:
                    orch.set_irc_status("error")
                    log.error("IRC: 10 неудачных попыток подключения. Остановка.")
                    return
                await asyncio.sleep(delay)

    try:
        orch_task = asyncio.create_task(orch.run())
        irc_task = asyncio.create_task(connect_and_listen())
        done, pending = await asyncio.wait(
            {orch_task, irc_task, asyncio.create_task(stop_event.wait())},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if admin_server is not None:
            admin_server.should_exit = True
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    finally:
        if config.db_path != ":memory:":
            repo.write_snapshot("snapshot.json")
        try:
            await irc.close()
        except Exception:
            pass
        repo.close()


async def main() -> None:
    config = Config()
    if not config.token or not config.nick:
        raise SystemExit("Заполните TWITCH_TOKEN, TWITCH_NICK в .env")
    if not config.channel:
        # Канал может быть уже сохранён в БД (выбран в админ-панели).
        repo = SQLiteRepository(config.db_path)
        try:
            active = repo.get_active_channel()
        finally:
            repo.close()
        if not active:
            raise SystemExit("Заполните TWITCH_CHANNEL в .env или добавьте активный канал в админ-панели")
    await run_bot(config)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)

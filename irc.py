"""Асинхронный IRC-клиент для Twitch (IRCv3 TAGS).

Основной путь: TLS irc.chat.twitch.tv:6697.
Фолбэк (если 6697 закрыт сетью): IRC over WebSocket wss://irc-ws.chat.twitch.tv:443
на стандартной библиотеке, без внешних зависимостей.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import struct
from dataclasses import dataclass, field

from config import Config
from models import Message

log = logging.getLogger(__name__)


def parse_tags(raw: str) -> dict[str, str]:
    if not raw.startswith("@"):
        return {}
    tags: dict[str, str] = {}
    for item in raw[1:].split(";"):
        if "=" in item:
            key, value = item.split("=", 1)
            tags[key] = value.replace("\\s", " ").replace("\\:", ";").replace("\\\\", "\\")
        else:
            tags[item] = ""
    return tags


def parse_irc_line(line: str) -> dict | None:
    tags: dict[str, str] = {}
    prefix = ""
    if line.startswith("@"):
        head, _, line = line.partition(" ")
        tags = parse_tags(head)
    if line.startswith(":"):
        prefix, _, line = line.partition(" ")
        prefix = prefix.lstrip(":")
    command, _, params = line.partition(" ")
    args = params.split(" :", 1)
    parts = args[0].split() if args[0] else []
    trailing = args[1] if len(args) > 1 else ""
    return {
        "tags": tags,
        "prefix": prefix,
        "command": command.upper(),
        "params": parts,
        "trailing": trailing,
    }


class WebSocketTransport:
    """Минимальный клиент RFC 6455 (текстовые фреймы, маскирование)."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer

    @classmethod
    async def connect(cls, host: str, port: int, path: str = "/") -> "WebSocketTransport":
        reader, writer = await asyncio.open_connection(host, port, ssl=True)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        writer.write(request)
        await writer.drain()
        status = await reader.readline()
        if b"101" not in status:
            writer.close()
            raise RuntimeError(f"WebSocket handshake failed: {status.decode().strip()}")
        while True:
            line = await reader.readline()
            if line in (b"\r\n", b"\n", b""):
                break
        return cls(reader, writer)

    async def send_line(self, line: str) -> None:
        payload = (line + "\r\n").encode("utf-8")
        mask = os.urandom(4)
        length = len(payload)
        if length < 126:
            header = bytes([0x81, 0x80 | length])
        elif length < 65536:
            header = bytes([0x81, 0x80 | 126]) + struct.pack("!H", length)
        else:
            header = bytes([0x81, 0x80 | 127]) + struct.pack("!Q", length)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.writer.write(header + mask + masked)
        await self.writer.drain()

    async def recv_line(self) -> str | None:
        while True:
            first = await self.reader.readexactly(2)
            opcode = first[0] & 0x0F
            length = first[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", await self.reader.readexactly(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", await self.reader.readexactly(8))[0]
            if first[1] & 0x80:
                mask = await self.reader.readexactly(4)
                payload = bytes(
                    b ^ mask[i % 4]
                    for i, b in enumerate(await self.reader.readexactly(length))
                )
            else:
                payload = await self.reader.readexactly(length)
            if opcode == 0x8:  # close
                return None
            if opcode == 0x9:  # ping → pong
                self.writer.write(bytes([0x8A, 0x80]) + os.urandom(4))
                await self.writer.drain()
                continue
            if opcode == 0x1:
                return payload.decode("utf-8", errors="replace").strip()

    async def close(self) -> None:
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except Exception:
            pass


@dataclass
class IRCConnection:
    config: Config
    reader: asyncio.StreamReader | None = None
    writer: asyncio.StreamWriter | None = None
    ws: WebSocketTransport | None = None
    on_message: object | None = field(default=None, repr=False)
    _out_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    _ready: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    @property
    def mode(self) -> str:
        return "websocket" if self.ws is not None else "irc-tls"

    async def connect(self) -> None:
        try:
            self.reader, self.writer = await asyncio.open_connection(
                self.config.irc_host, self.config.irc_port, ssl=True
            )
            log.info("Подключились по TLS IRC %s:%d", self.config.irc_host, self.config.irc_port)
        except (OSError, UnicodeError) as exc:
            log.warning(
                "Прямой IRC %s:%d недоступен (%s), пробуем IRC over WebSocket",
                self.config.irc_host, self.config.irc_port, exc,
            )
            self.ws = await WebSocketTransport.connect("irc-ws.chat.twitch.tv", 443)
            log.info("Подключились по IRC over WebSocket wss://irc-ws.chat.twitch.tv:443")

        await self._raw(f"PASS oauth:{self.config.token}")
        await self._raw(f"NICK {self.config.nick}")
        await self._raw("CAP REQ :twitch.tv/tags twitch.tv/commands")
        await self._raw(f"JOIN #{self.config.channel}")

    async def _raw(self, line: str) -> None:
        async with self._out_lock:
            if self.ws is not None:
                await self.ws.send_line(line)
            elif self.writer is not None:
                self.writer.write((line + "\r\n").encode("utf-8"))
                await self.writer.drain()

    async def send(self, text: str) -> None:
        await self._raw(f"PRIVMSG #{self.config.channel} :{text}")

    async def close(self) -> None:
        if self.ws is not None:
            await self.ws.close()
            self.ws = None
        elif self.writer is not None:
            self.writer.close()
            try:
                await self.writer.wait_closed()
            finally:
                self.writer = None
                self.reader = None

    async def _read_line(self) -> str | None:
        if self.ws is not None:
            return await self.ws.recv_line()
        if self.reader is None:
            return None
        raw = await self.reader.readline()
        if not raw:
            return None
        return raw.decode("utf-8", errors="replace").strip()

    async def listen(self) -> None:
        while True:
            line = await self._read_line()
            if line is None:
                break
            if not line:
                continue
            if line.startswith("PING"):
                await self._raw("PONG" + line[4:])
                continue
            parsed = parse_irc_line(line)
            if parsed is None:
                continue
            if parsed["command"] == "001":
                self._ready.set()
                log.info("Авторизация на Twitch IRC подтверждена (001)")
                continue
            if parsed["command"] in ("464", "401"):
                raise RuntimeError(
                    f"Twitch отклонил подключение: {parsed['trailing'] or parsed['params']}"
                )
            if parsed["command"] == "PRIVMSG":
                nick = parsed["prefix"].split("!", 1)[0] if parsed["prefix"] else ""
                if nick.lower() == self.config.nick.lower():
                    continue
                msg = Message(
                    nick=nick,
                    text=parsed["trailing"],
                    tags=parsed["tags"],
                )
                if self.on_message is not None:
                    await self.on_message(msg)

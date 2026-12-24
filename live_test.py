"""Live IRC integration test (manual-run).

Requires a second Twitch account (tester) and a running bot in the same channel.

Env/.env:
  TEST_TWITCH_NICK=...
  TEST_TWITCH_TOKEN=oauth:...
  TEST_TWITCH_CHANNEL=...   (defaults to TWITCH_CHANNEL)
  BOT_NICK=...              (defaults to TWITCH_NICK)
  TEST_TIMEOUT_SEC=45        (per expectation)

Run: python live_test.py
"""

from __future__ import annotations

import asyncio
import os
import ssl
import time
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: str = ".env") -> None:
    env_file = Path(path)
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


def env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


@dataclass
class Result:
    name: str
    ok: bool
    detail: str
    sent: list[str] = field(default_factory=list)
    got: list[str] = field(default_factory=list)


class LiveIRC:
    def __init__(self, nick: str, token: str, channel: str, bot_nick: str):
        self.nick = nick.lower()
        self.token = token
        self.channel = channel.lower().lstrip("#")
        self.bot_nick = bot_nick.lower()
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.inbox: asyncio.Queue[str] = asyncio.Queue()

    async def connect(self) -> None:
        ctx = ssl.create_default_context()
        self.reader, self.writer = await asyncio.open_connection("irc.chat.twitch.tv", 6697, ssl=ctx)
        await self._send_raw(f"PASS {self.token}")
        await self._send_raw(f"NICK {self.nick}")
        await self._send_raw("CAP REQ :twitch.tv/tags twitch.tv/commands")
        await self._send_raw(f"JOIN #{self.channel}")
        # wait for 001
        await self._wait_for(lambda s: " 001 " in s, timeout=20)
        # drain join noise a bit
        await asyncio.sleep(1)

    async def close(self) -> None:
        if self.writer:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass

    async def _send_raw(self, line: str) -> None:
        assert self.writer is not None
        self.writer.write((line + "\r\n").encode("utf-8"))
        await self.writer.drain()

    async def send(self, text: str) -> None:
        await self._send_raw(f"PRIVMSG #{self.channel} :{text}")

    async def _pump(self) -> None:
        assert self.reader is not None
        while True:
            line = await self.reader.readline()
            if not line:
                raise ConnectionError("IRC disconnected")
            text = line.decode("utf-8", errors="replace").strip()
            if text.startswith("PING"):
                await self._send_raw("PONG :tmi.twitch.tv")
                continue
            await self.inbox.put(text)

    async def _wait_for(self, pred, timeout: float) -> str:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            left = end - time.monotonic()
            try:
                line = await asyncio.wait_for(self.inbox.get(), timeout=max(0.1, left))
            except asyncio.TimeoutError:
                break
            if pred(line):
                return line
        raise TimeoutError("timeout")

    def _parse_privmsg(self, line: str) -> tuple[str, str] | None:
        # :nick!nick@nick.tmi.twitch.tv PRIVMSG #chan :message
        if " PRIVMSG " not in line:
            return None
        prefix, _, rest = line.partition(" PRIVMSG ")
        _, _, msg = rest.partition(" :")
        nick = prefix.split("!", 1)[0].lstrip(":").lower()
        return nick, msg

    async def expect_bot(self, predicate, timeout: float, sent: list[str]) -> str:
        end = time.monotonic() + timeout
        seen: list[str] = []
        while time.monotonic() < end:
            left = end - time.monotonic()
            try:
                line = await asyncio.wait_for(self.inbox.get(), timeout=max(0.1, left))
            except asyncio.TimeoutError:
                break
            pm = self._parse_privmsg(line)
            if pm is None:
                continue
            nick, msg = pm
            if nick == self.bot_nick:
                seen.append(msg)
                if predicate(msg):
                    return msg
        raise AssertionError(f"expected bot message not found; seen={seen[-10:]}; sent={sent[-5:]}")


async def run() -> int:
    nick = env("TEST_TWITCH_NICK")
    token = env("TEST_TWITCH_TOKEN")
    channel = env("TEST_TWITCH_CHANNEL", env("TWITCH_CHANNEL"))
    bot_nick = env("BOT_NICK", env("TWITCH_NICK"))
    timeout = float(env("TEST_TIMEOUT_SEC", "45"))

    missing = [k for k, v in {"TEST_TWITCH_NICK": nick, "TEST_TWITCH_TOKEN": token, "TEST_TWITCH_CHANNEL": channel, "BOT_NICK/TWITCH_NICK": bot_nick}.items() if not v]
    if missing:
        print("FAIL setup: missing env vars:", ", ".join(missing))
        print("Set them in .env or environment. Do NOT print tokens.")
        return 2

    irc = LiveIRC(nick=nick, token=token, channel=channel, bot_nick=bot_nick)
    results: list[Result] = []

    async def scenario(name: str, fn):
        sent: list[str] = []
        got: list[str] = []
        try:
            detail = await fn(sent, got)
            results.append(Result(name, True, detail, sent, got))
            print(f"[PASS] {name}: {detail}")
        except Exception as e:
            results.append(Result(name, False, str(e), sent, got))
            print(f"[FAIL] {name}: {e}")
            if got:
                print(f"       got: {got[-5:]}")
            if sent:
                print(f"       sent: {sent[-5:]}")

    await irc.connect()
    pump = asyncio.create_task(irc._pump())
    try:
        # 0. setup: make tester joined as faction A may fail if already joined; handle
        async def s_join(sent, got):
            msg = "!вступить A"
            sent.append(msg); await irc.send(msg)
            try:
                m = await irc.expect_bot(lambda s: ("присягнул" in s.lower() and nick.lower() in s.lower()) or "уже присягнул" in s.lower(), timeout=max(timeout, 35), sent=sent)
                got.append(m); return m
            except AssertionError:
                # maybe batched differently
                m = await irc.expect_bot(lambda s: "присягнул" in s.lower() or "уже присягнул" in s.lower(), timeout=10, sent=sent)
                got.append(m); return m
        await scenario("join A (batch/или уже присягнул)", s_join)

        async def s_status(sent, got):
            msg = "!статус"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: "ресурсы" in s.lower() and ("титул" in s.lower() or "ур." in s.lower()), timeout=20, sent=sent)
            got.append(m); return m[:160]
        await scenario("status", s_status)

        async def s_attack(sent, got):
            msg = "!атака"
            sent.append(msg); await irc.send(msg)
            # either accepted or "Окно закрыто" depending on phase
            m = await irc.expect_bot(lambda s: ("зафиксировано" in s.lower() or "окно закрыто" in s.lower() or "приказ" in s.lower()), timeout=20, sent=sent)
            got.append(m); return m[:160]
        await scenario("attack (ok or window closed)", s_attack)

        async def s_attack_outside(sent, got):
            # send a plain non-command to avoid dup suppression? no, command is fine
            msg = "!атака"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: ("окно закрыто" in s.lower() or "зафиксировано" in s.lower() or "слишком рано" in s.lower()), timeout=20, sent=sent)
            got.append(m); return m[:160]
        await scenario("attack again (outside window/too early/ok)", s_attack_outside)

        async def s_recipes(sent, got):
            msg = "!рецепты"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: "рецепты" in s.lower() and "щит" in s.lower(), timeout=20, sent=sent)
            got.append(m); return f"len={len(m)}"
        await scenario("recipes", s_recipes)

        async def s_craft(sent, got):
            msg = "!крафт щит"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: ("создано" in s.lower() or "недостаточно" in s.lower() or "межмисс" in s.lower() or "арсенал" in s.lower()), timeout=20, sent=sent)
            got.append(m); return m[:160]
        await scenario("craft shield", s_craft)

        async def s_intel(sent, got):
            msg = "!разведка"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: ("окно закрыто" in s.lower() or "развед" in s.lower() or "зафиксировано" in s.lower()), timeout=20, sent=sent)
            got.append(m); return m[:160]
        await scenario("intel (ok or window closed)", s_intel)

        async def s_stop(sent, got):
            msg = "!стоп"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: "стоп" in s.lower() or "пауза" in s.lower() or "останов" in s.lower(), timeout=15, sent=sent)
            got.append(m); return m[:160]
        await scenario("stop (mod-only, нужен mod у тестера)", s_stop)

        async def s_start(sent, got):
            msg = "!старт"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: "старт" in s.lower() or "возобнов" in s.lower() or "работ" in s.lower() or "не останов" in s.lower(), timeout=15, sent=sent)
            got.append(m); return m[:160]
        await scenario("start (mod-only, нужен mod у тестера)", s_start)

        async def s_summary(sent, got):
            msg = "!сводка"
            sent.append(msg); await irc.send(msg)
            m = await irc.expect_bot(lambda s: "репутация" in s.lower() or "топ зрителей" in s.lower() or "импакт" in s.lower(), timeout=20, sent=sent)
            got.append(m); return m[:160]
        await scenario("summary (mod-only, нужен mod у тестера)", s_summary)

    finally:
        pump.cancel()
        try:
            await pump
        except Exception:
            pass
        await irc.close()

    passed = sum(1 for r in results if r.ok)
    failed = [r for r in results if not r.ok]
    print("\n=== LIVE TEST SUMMARY ===")
    print(f"PASS: {passed}")
    print(f"FAIL: {len(failed)}")
    for r in failed:
        print(f" - {r.name}: {r.detail}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))

"""Spam Scoring для не-командных сообщений (Этап 8)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from config import Config


URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
MENTION_RE = re.compile(r"@\w+")
REPEAT_CHAR_RE = re.compile(r"(.)\1{4,}", re.DOTALL)
EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U00002600-\U000026FF"
    "]",
    flags=re.UNICODE,
)

PRESETS = {
    "soft": {"threshold": 4, "caps_pct": 80, "emoji_max": 8, "wall_len": 300},
    "medium": {"threshold": 3, "caps_pct": 70, "emoji_max": 5, "wall_len": 200},
    "hard": {"threshold": 2, "caps_pct": 60, "emoji_max": 3, "wall_len": 150},
}


@dataclass(frozen=True)
class SpamResult:
    score: int
    blocked: bool
    reasons: tuple[str, ...]


def _preset(cfg: Config) -> dict:
    preset = PRESETS.get((cfg.spam_preset or "medium").lower(), PRESETS["medium"])
    # explicit threshold overrides preset if configured differently? keep threshold from cfg, others from preset
    return {
        "threshold": cfg.spam_score_threshold,
        "caps_pct": preset["caps_pct"],
        "emoji_max": preset["emoji_max"],
        "wall_len": preset["wall_len"],
    }


def score_message(text: str, *, is_duplicate: bool, cfg: Config) -> SpamResult:
    p = _preset(cfg)
    score = 0
    reasons: list[str] = []
    t = text or ""

    if URL_RE.search(t):
        score += 2
        reasons.append("link")
    if MENTION_RE.search(t):
        score += 1
        reasons.append("mention")
    if is_duplicate:
        score += 3
        reasons.append("duplicate")

    letters = [c for c in t if c.isalpha()]
    if len(t) > 10 and letters:
        caps_pct = sum(1 for c in letters if c.isupper()) * 100 / len(letters)
        if caps_pct > p["caps_pct"]:
            score += 1
            reasons.append("caps")

    emoji_count = len(EMOJI_RE.findall(t))
    if emoji_count > p["emoji_max"]:
        score += 1
        reasons.append("emoji")

    if len(t) > p["wall_len"]:
        score += 1
        reasons.append("wall")

    if REPEAT_CHAR_RE.search(t):
        score += 1
        reasons.append("repeat_chars")

    return SpamResult(score=score, blocked=score >= p["threshold"], reasons=tuple(reasons))

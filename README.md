# Faction RPG Twitch Bot

A Twitch IRC chat bot that runs a faction-based RPG loop in a channel: players join a faction, submit orders during mission windows, and the game resolves outcomes with loot, XP, crafting, and progression. Includes a built-in web admin panel for live configuration and moderation.

## Features

- Twitch IRC connection (standard library sockets) with message parsing and command handling
- Faction game loop: announcements, order window, resolution, results, intermission
- Player progression: XP, levels, loot, crafting/recipes, arsenal, intel reserve
- Anti-spam / rate limiting (cooldowns, duplicate detection, batching)
- Admin web panel (FastAPI + Jinja2 + uvicorn) for runtime tuning and control
- SQLite persistence (`bot_state.db` by default)
- Scenario/missions data and balance simulation utilities

## Requirements

- Python 3.11+ (tested on 3.14)
- A Twitch account for the bot with an OAuth token
- Moderator rights in the target channel recommended

## Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/Frootss/faction-rpg-twitch-bot.git
   cd faction-rpg-twitch-bot
   ```

2. Create your environment file:

   ```bash
   cp .env.example .env
   ```

3. Fill in `.env`:

   ```env
   TWITCH_TOKEN=oauth:your_bot_oauth_token
   TWITCH_NICK=your_bot_nick
   TWITCH_CHANNEL=target_channel
   ADMIN_TOKEN=long_random_admin_token
   MODERATORS=mod_nick1,mod_nick2
   ```

   Notes:
   - `TWITCH_TOKEN` is the OAuth token for the bot account (not the broadcaster account, unless they are the same).
   - `TWITCH_CHANNEL` is the channel name without `#`.
   - `ADMIN_TOKEN` protects the admin panel; use a long random value.
   - `DB_PATH` defaults to `bot_state.db`. Each deployment should use its own database.

4. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

5. Run the bot:

   ```bash
   python main.py
   ```

## Configuration

Runtime configuration is loaded from environment variables (see `.env.example` and `config.py`). Key groups:

- **Mission timing:** `FIRST_MISSION_MINUTES`, `ANNOUNCE_BEFORE_MINUTES`, `ORDER_WINDOW_MINUTES`, `RESOLUTION_MINUTES`, `RESULT_MINUTES`, `INTERMISSION_MINUTES`
- **XP:** `XP_STREAM_CAP`, `XP_MESSAGE_COOLDOWN_SEC`, `XP_HOUR_CAP`
- **Game balance:** `ARSENAL_LIMIT`, `FALSE_TRAIL_PERCENT`, `INTEL_RESERVE_CAP`, `INTEL_RESERVE_BONUS`
- **Anti-spam:** `SPAM_LIMIT_SEC`, `DUPLICATE_WINDOW_SEC`, `BATCH_INTERVAL_SEC`, `JOIN_COOLDOWN_SEC`, `SWITCH_COOLDOWN_SEC`, `SPAM_SCORE_THRESHOLD`, `SPAM_PRESET`
- **Admin panel:** `ADMIN_HOST`, `ADMIN_PORT` (if configured), `ADMIN_TOKEN`

Many values can also be adjusted live through the admin panel.

## Project structure

- `main.py` - entry point (IRC + orchestrator + admin server)
- `config.py` - environment/config loading
- `irc.py` - Twitch IRC connection
- `orchestrator.py` / `cycle.py` / `mission.py` - game loop and mission flow
- `commands/`, `parser.py` - chat command parsing/handling
- `storage.py` / `models.py` - SQLite persistence and data models
- `crafting.py`, `missions_data.py`, `narration.py`, `templates.py` - game content/logic
- `admin.py`, `web_templates/` - admin web panel
- `scenarios/`, `tests/` - scenario and test helpers
- `balance_sim.py`, `stress_test.py`, `regression.py`, `live_test.py` - simulation/testing utilities

## Notes

- Do not commit your `.env` or `bot_state.db`.
- The admin panel is intended for trusted operators; keep `ADMIN_TOKEN` secret and bind the admin host appropriately.

# Hero-Zero-Bot (3.0)

A multi-functional Python bot to automate Hero Zero progression.

Based on the bots created by [Ali-smh](https://github.com/Ali-smh/Hero-Zero-Bot) and updated by JoeBowl.

## What It Automates

- **Quests & Trainings:** Chooses the best available quests and trainings based on `REWARD_WEIGHTS` in `src/config.py`. Uses in-game coins (never premium currency) when refilling quest energy.
- **Hideout & Inventory:** Collects hideout room resources and automatically sells lower-quality items that are worse than your equipped gear.
- **Guild Battles:** Claims finished guild battle / guild dungeon rewards and joins pending ones.
- **Expedition Event:** Claims free reveal items, opens the highest-value neighboring cells, collects rewards, automatically triggers the active skill when energy is full (with error-based threshold fallback), and advances through exit cells.
- **Dungeons (Special Quests):** Runs available dungeon quests from easiest to hardest (`npc_level`, `hardmode_difficulty`, `mode`), respects the fail cooldown, and logs failed quests in `src/dungeon_fails.json` so they are skipped until your stats/level improve (or 24 hours pass).
- **Treasure Event:** Claims free reveal items and solves the board using a probability-based solver (`scipy` + `numpy`).
- **Optional (disabled by default):** Duels, League Duels, World Boss, and Boosters.

---

## Requirements

- **Python 3.x**
- Install `requests`:

```bash
pip install requests
```

If `solve_treasure_event = True` in `src/config.py`, also install:

```bash
pip install numpy scipy
```

---

## Setup Guide (Step by Step)

Before running the bot, prepare **3 files inside the `src/` folder**:
1. `src/defaultHeaders.txt`
2. `src/defaultBody.txt`
3. `src/constants.json`

### Step 1: Capture the `autoLoginUser` Request

1. Open Hero Zero in your browser and log in.
2. Press **F12** to open Developer Tools and go to the **Network** tab.
3. Filter by **Fetch/XHR** and type `request` in the filter box.
4. Refresh the game page (or log back in).
5. Find a `POST` request to `request.php` whose **Payload / Form Data** contains:
   ```text
   action: autoLoginUser
   ```
   *(Keep this request open for Steps 2 and 3.)*

---

### Step 2: Fill in `src/defaultHeaders.txt`

This file must contain the raw HTTP request line on the first line, followed by `Header: Value` lines.

1. Open the `autoLoginUser` request's **Headers** section (in Firefox, toggle **Raw** to copy it directly in this format).
2. Paste it into `src/defaultHeaders.txt`:

```http
POST /request.php HTTP/1.1
Host: YOUR_SERVER_DOMAIN
User-Agent: YOUR_USER_AGENT
Accept: */*
Accept-Language: en-US,en;q=0.9
Content-Type: application/x-www-form-urlencoded
Origin: YOUR_ORIGIN_URL
Referer: YOUR_REFERER_URL
```

**Notes:**
- The **first line** must be `POST /request.php HTTP/1.1` (match the exact path if your server differs).
- The `Host:` line is **required**.
- If copying from Chrome, remove pseudo-headers starting with `:` (such as `:authority:`, `:method:`, `:path:`, `:scheme:`) and make sure the request line and `Host:` header are present.
- `Content-Length`, `Accept-Encoding`, and `Connection` are handled automatically on standard requests.

---

### Step 3: Fill in `src/defaultBody.txt`

The bot reads `src/defaultBody.txt` **one `key=value` pair per line** (do **not** keep everything joined by `&` on one line).

1. Open the **Payload / Form Data** tab of the same `autoLoginUser` request.
2. Place each parameter on its own line inside `src/defaultBody.txt`:

```text
existing_session_id=YOUR_SESSION_ID
existing_user_id=YOUR_USER_ID
client_id=YOUR_CLIENT_ID
app_version=YOUR_APP_VERSION
action=autoLoginUser
user_id=0
user_session_id=0
client_version=YOUR_CLIENT_VERSION
build_number=YOUR_BUILD_NUMBER
auth=YOUR_AUTH_HASH
rct=2
keep_active=true
device_id=web
device_type=web
```

**Tip:** If you copied the raw URL-encoded string (`key1=val1&key2=val2&...`), replace every `&` with a line break.

*(The bot recalculates `auth` automatically for each action. If your session expires, capture a fresh `autoLoginUser` request and update both `defaultHeaders.txt` and `defaultBody.txt`.)*

---

### Step 4: Generate `src/constants.json` with `getConstants.py`

The bot uses `src/constants.json` for energy refill costs, item templates/set bonuses, event cooldowns, expedition skill costs, and dungeon cooldowns.

1. In your browser, open **F12 → Network** and refresh Hero Zero.
2. Filter for:
   ```text
   constants_json.data
   ```
3. You should see a request similar to:
   ```text
   [https://hz-static-2.akamaized.net/assets/data/constants_json.data](https://hz-static-2.akamaized.net/assets/data/constants_json.data)?(...)
   ```
4. Right-click it and open it in a new tab (or copy its URL into a new tab) to download the file.
5. Save the downloaded file inside **`src/`** as:
   ```text
   src/constants_json.data
   ```
6. Open a terminal in the **root project folder** (the folder containing `src/`, **not** inside `src/`) and run:

```bash
python src/getConstants.py
```

7. Once it prints `Saved full JSON to constants.json`, `src/constants.json` is ready.

*(Re-run this step after major game updates if the bot reports missing constants, item templates, or event values.)*

---

### Step 5: Configure `src/config.py`

All automation switches, selling rules, scoring weights, and cooldown timers live in `src/config.py`.

#### Feature Flags

| Setting | Default | Description |
| :--- | :---: | :--- |
| `quests` | `True` | Runs the highest-scoring quest and buys quest energy with coins when needed. |
| `train` | `True` | Starts and completes trainings and training quests, claiming star rewards. |
| `duels` | `False` | Fights duels against the best opponent. **Note:** `start_duel` in `src/bot.py` currently has `"server_id": "pt13"` hardcoded—update it to your server before enabling. |
| `league_duels` | `False` | Runs league fights up to the daily limit when unlocked. |
| `collect_hideout_rooms` | `True` | Collects resources from hideout rooms (`main_building`, `stone_production`, `glue_production`, `xp_production`). |
| `sell_inventory` | `True` | Periodically sells bag items matching the quality rules below (also runs automatically when inventory is full during reward claims). |
| `world_boss` | `False` | Attacks active world boss events when eligible. |
| `claim_treasure_event` | `True` | Assigns active Treasure events and claims free reveal items. |
| `solve_treasure_event` | `True` | Solves the Treasure event board automatically (requires `numpy` and `scipy`). |
| `buy_boosters` | `False` | Auto-renews boosters when expiring within `BOOSTER_BUFFER`. **Note:** `do_buy_boosters` in `src/tasks.py` buys specific booster IDs (`booster_quest2`, `booster_stats2`, `booster_work2`, `booster_league1`) for a 4-day duration (`345600` seconds)—review before enabling. |
| `guild_battles` | `True` | Claims finished guild battles/guild dungeon battles and joins pending ones. |
| `claim_expedition_event` | `True` | Claims free Expedition event reveal items. |
| `solve_expedition_event` | `True` | Opens neighboring Expedition cells prioritizing the most unopened neighbors and collects cell rewards. |
| `use_expedition_skill` | `True` | Automatically activates the Expedition skill (e.g. `x2`) when energy meets the required cost. |
| `collect_expedition_exit` | `True` | Collects the Expedition exit cell (`t=1`) as soon as it is found to advance to the next level without wasting extra reveal items. |
| `dungeons` | `True` | Runs available dungeon quests from easiest to hardest (`npc_level`, `hardmode_difficulty`, `mode`). |
| `retry_failed_dungeons` | `True` | If every available dungeon quest has recently failed, retries the oldest failed one instead of idling. |

#### Inventory Selling Rules

Only items currently in your bag (`bag_item*`) are checked, and **only items that are worse than your equipped gear** (`upgrade_value < 0`) are sold.

| Setting | Default | Description |
| :--- | :---: | :--- |
| `sell_common` | `True` | Sell common items (quality `1`). |
| `sell_rare` | `True` | Sell rare items (quality `2`). |
| `sell_epic` | `False` | Sell epic items (quality `3`). |

#### `REWARD_WEIGHTS` (Quest & Training Scoring)

Each quest/training reward is multiplied by its weight, divided by duration/cost (`quest_cost * 60` for quests, `training_cost * 100` for trainings), and quests are then multiplied by the matching timer/difficulty factor.

Keys use `(reward_name, specific_value)` or `(reward_name, None)` as a fallback for any value of that reward type. If the game introduces an unknown reward key, the bot stops with a `RuntimeError` so you can add its weight here.

| Key | Default | Category |
| :--- | :---: | :--- |
| `("xp", None)` | `1.0` | Standard resource |
| `("coins", None)` | `0.0` | Standard resource (ignored by default) |
| `("premium", None)` | `1e10` | Standard resource (always prioritized) |
| `("statPoints", None)` | `1e4` | Training |
| `("training_progress", None)` | `1e3` | Training |
| `("item", None)` | `1e3` | Multiplier for positive item stat upgrades |
| `("new_item", None)` | `1e4` | Bonus for unowned item appearances |
| `("timer", None)` | `0.1` | Quest type multiplier (time-based) |
| `("fight_difficulty_1", None)` | `0.96` | Quest type multiplier (easy fight) |
| `("fight_difficulty_2", None)` | `0.9` | Quest type multiplier (medium fight) |
| `("fight_difficulty_3", None)` | `0.7` | Quest type multiplier (hard fight) |
| `("dungeon_key", None)` | `2e3` | Event / progression reward |
| `("story_dungeon_item", None)` | `2e3` | Event / progression reward |
| `("repeat_story_dungeon_index", None)` | `2e3` | Event / progression reward |
| `("herobook_item_epic", None)` | `1e5` | Event / Herobook reward |
| `("herobook_item_rare", None)` | `1e4` | Event / Herobook reward |
| `("herobook_item_common", None)` | `1e4` | Event / Herobook reward |
| `("slotmachine_jetons", None)` | `1e3` | Event / minigame reward |
| `("event_item", None)` | `2e3` | Generic event item fallback (you can also override specific identifiers, e.g. `("event_item", "easter_eggs"): 2e3`) |

#### `TIMERS` (Cooldowns & Intervals)

All values are in **seconds** unless noted otherwise.

| Key | Default | Description |
| :--- | :---: | :--- |
| `QUEST_RECHECK` | `1` | Wait time before checking for a new quest after completion (also added to active task waits). |
| `WAIT_AFTER_DUEL_CONFLICT` | `60` | Wait time in `do_quest` if a duel is currently active. |
| `CHECK_QUEST_COMPLETE` | `60` | Retry interval when a quest is not finished yet (`errFinishNotYetCompleted`). |
| `TRAINING_FINISH_COOLDOWN` | `600` | Wait time (10 min) after a training finishes before starting another. |
| `HIDEOUT_COLLECTION_RATE` | `0.2` | Delay between individual hideout room collection requests. |
| `HIDEOUT_COOLDOWN` | `1800` | Wait time (30 min) between hideout collection cycles. |
| `BETWEEN_FIGHTS_COOLDOWN` | `1` | Delay between consecutive duel / league duel fights. |
| `DUEL_COOLDOWN` | `480` | Wait time (8 min) between duel task cycles. |
| `LEAGUE_DUEL_COOLDOWN` | `7200` | Wait time (2 hr) between league duel task cycles. |
| `GUILD_BATTLES_COOLDOWN` | `14400` | Wait time (4 hr) between guild battle checks. |
| `TREASURE_EVENT_COOLDOWN` | `10800` | Fallback wait time (3 hr) for Treasure event checks when solver is disabled. |
| `TREASURE_EVENT_CHECK_RETRY` | `60` | Retry interval when Treasure event is on cooldown or unavailable. |
| `EXPEDITION_EVENT_COOLDOWN` | `10800` | Fallback wait time (3 hr) for Expedition checks when solver is disabled. |
| `EXPEDITION_EVENT_CHECK_RETRY` | `60` | Retry interval when Expedition hits a cooldown or transient issue. |
| `DUNGEON_FAIL_COOLDOWN` | `3600` | Fallback wait time (60 min) after a failed dungeon fight if `dungeon_quest_cooldown` is missing from `constants.json`. |
| `DUNGEON_RECHECK_COOLDOWN` | `3600` | Wait time (1 hr) when no dungeon quests are currently available. |
| `DUNGEON_CHECK_RETRY` | `60` | Retry interval after a dungeon request error. |
| `SELL_INVENTORY_COOLDOWN` | `1800` | Wait time (30 min) between scheduled inventory cleanups. |
| `BOOSTER_BUFFER` | `172800` | Renew boosters when they have 48 hr (2 days) or less remaining. |
| `FALLBACK_TIMER` | `3600` | Generic 1 hr fallback wait time (e.g. no upcoming world boss times). |
| `DAILY_RESET_BUFFER_MINUTES` | `5` | **Minutes** after midnight (`00:05`) used by `time_until_daily_reset()`. |
| `DAILY_RESET_HOUR` | `0` | Defined in `config.py` (currently unused by `time_until_daily_reset()`). |
| `DAILY_RESET_MINUTE` | `0` | Defined in `config.py` (currently unused by `time_until_daily_reset()`). |

*(Top-level `COOLDOWN = 5` is also defined in `src/config.py`, though currently unused by the task scheduler.)*

---

### Step 6: Run the Bot

Open a terminal in the **root project folder** and run:

```bash
python -m src.main
```

The bot logs in, stores the current state in `src/autoLoginUser.json`, logs responses to `src/log.txt`, tracks dungeon failures in `src/dungeon_fails.json`, and runs all enabled tasks automatically.

---

## Security Warning

**Never upload or share** these personal files publicly on GitHub:
- `src/defaultHeaders.txt`
- `src/defaultBody.txt`
- `src/autoLoginUser.json`
- `src/log.txt`
- `src/dungeon_fails.json`
- `src/constants_json.data`

They contain your session credentials, account IDs, or gameplay logs.

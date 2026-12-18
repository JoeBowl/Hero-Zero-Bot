# Hero-Zero-Bot (3.0)

A multi-functional Python bot to automate Hero Zero progression.

Based on the bots created by [Ali-smh](https://github.com/Ali-smh/Hero-Zero-Bot) and updated by JoeBowl.

## What It Automates

- **Quests & Trainings:** Picks the best available quests and trainings based on `REWARD_WEIGHTS` in `src/config.py`.
- **Hideout & Inventory:** Collects hideout room resources and automatically sells lower-quality items when enabled.
- **Guild Battles:** Checks, claims rewards from, and joins pending guild battles and guild dungeon battles.
- **Expedition Event:** Claims free reveal items, digs the highest-value neighboring cells, collects rewards, uses the active skill when energy is full, and advances through exit cells.
- **Dungeons (Special Quests):** Automatically runs available dungeon quests from easiest to hardest (`npc_level`, `hardmode_difficulty`, `mode`), respects the fail cooldown, and skips recently failed quests in `src/dungeon_fails.json` until your stats/level improve (or after 24 hours).
- **Treasure Event:** Claims free reveal items and uses a probability-based solver.
- **Optional (disabled by default):** Duels, League Duels, World Boss, and Boosters.

---

## Requirements

- **Python 3.x**
- Install required packages:

```bash
pip install requests
```

If `solve_treasure_event = True` in `src/config.py`, also install:

```bash
pip install numpy scipy
```

---

## Setup Guide (Step by Step)

Before running the bot, you need to prepare **3 files inside the `src/` folder**:
1. `src/defaultHeaders.txt`
2. `src/defaultBody.txt`
3. `src/constants.json`

### Step 1: Capture the `autoLoginUser` Request

1. Open Hero Zero in your browser and log in.
2. Press **F12** to open Developer Tools and go to the **Network** tab.
3. Filter by **Fetch/XHR** and type `request` in the filter box.
4. Refresh the game page (or log back in).
5. Look for a `POST` request to `request.php` whose **Payload / Form Data** contains:
   ```text
   action: autoLoginUser
   ```
   *(Keep this request open for Steps 2 and 3.)*

---

### Step 2: Fill in `src/defaultHeaders.txt`

This file must contain the raw HTTP request line on the first line, followed by `Header: Value` lines.

1. Open the `autoLoginUser` request's **Headers** section (in Firefox you can enable **Raw** to see it in this exact format).
2. Paste it into `src/defaultHeaders.txt` using this format:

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

**Important notes:**
- The **first line** must be `POST /request.php HTTP/1.1` (exact path if different for your server).
- The `Host:` line is **required**.
- If you copy headers from Chrome and see lines starting with `:` (like `:authority:`, `:method:`, `:path:`, `:scheme:`), **remove those lines** and make sure `POST /request.php HTTP/1.1` and `Host: ...` are present.
- `Content-Length`, `Accept-Encoding`, and `Connection` are handled automatically by the bot, so you do not need to worry about them.

---

### Step 3: Fill in `src/defaultBody.txt`

The bot reads `src/defaultBody.txt` **one `key=value` pair per line** (NOT separated by `&` on a single line).

1. Go to the **Payload / Form Data** tab of the same `autoLoginUser` request.
2. Put each parameter on its own line inside `src/defaultBody.txt`, like this:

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

**Tip:** If you copied the **Raw / URL-encoded** payload (`key1=val1&key2=val2&...`), replace every `&` with a new line so each `key=value` sits on its own line.

*(The bot automatically recalculates `auth` for each request, and uses the values in this file to stay logged in. If your session expires or stops working, grab a fresh `autoLoginUser` request and update `defaultHeaders.txt` and `defaultBody.txt`.)*

---

### Step 4: Generate `src/constants.json` using `getConstants.py`

The bot needs `src/constants.json` for energy refill costs, item sets, event cooldowns, skill costs, and dungeon cooldowns. You can generate (or update) it from the browser:

1. In your browser, open **F12 → Network** and refresh Hero Zero.
2. In the filter box, search for:
   ```text
   constants_json.data
   ```
3. You will see a request similar to:
   ```text
   [https://hz-static-2.akamaized.net/assets/data/constants_json.data](https://hz-static-2.akamaized.net/assets/data/constants_json.data)?(...)
   ```
4. Right-click that request and open it in a new tab (or copy its URL and open it) to download the file.
5. Save the downloaded file inside the **`src/`** folder with the exact name:
   ```text
   src/constants_json.data
   ```
6. Open a terminal in the **main project folder** (the folder that contains `src/`, **not** inside `src/`) and run:

```bash
python src/getConstants.py
```

7. You should see `Saved full JSON to constants.json`. This creates `src/constants.json`.

*(Repeat this step whenever the game releases a big update or the bot warns about missing constants/event values.)*

---

### Step 5: Configure `src/config.py`

Open `src/config.py` and turn features on or off (`True` / `False`) as you prefer:

- `quests`, `train`, `collect_hideout_rooms`, `sell_inventory`, `guild_battles`
- `claim_expedition_event`, `solve_expedition_event`, `use_expedition_skill`, `collect_expedition_exit`
- `dungeons`, `retry_failed_dungeons`
- `claim_treasure_event`, `solve_treasure_event`
- `duels`, `league_duels`, `world_boss`, `buy_boosters`
- `sell_common`, `sell_rare`, `sell_epic`

---

### Step 6: Run the Bot

Open a terminal in the **main project folder** and run:

```bash
python -m src.main
```

The bot will log in, save the game state to `src/autoLoginUser.json`, log requests to `src/log.txt`, and run enabled tasks automatically.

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

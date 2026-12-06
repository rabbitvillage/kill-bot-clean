# kill-bot

A small Telegram group-moderation bot that bans spam accounts by comparing each
sender's profile photo against a set of reference images (perceptual hash /
pHash), and by matching a keyword blocklist.

## How it works

- The first time a user speaks in a group, the bot downloads their profile photo,
  computes its pHash and compares it with every reference image.
- If the Hamming distance is at or below the threshold (default 10), or the
  message contains a blocked keyword, the bot deletes the message, bans the
  user, posts a notice in the group and sends a private notice to the owner.
- Users that pass are cached in memory and not re-checked until `/reset`.
- All state (checked users, ban log) is in memory only; restarting the bot clears it.

Single file: `tg_bot.py` (python-telegram-bot v20+, Pillow, imagehash).

## Setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in the values, then export them
mkdir -p reference     # put reference avatar images here
```

The bot reads configuration from environment variables (it does not load
`.env` itself; use your shell, `env $(cat .env | xargs)`, systemd
`EnvironmentFile=`, etc.).

| Variable | Required | Description |
|---|---|---|
| `BOT_TOKEN` | yes | Telegram bot token from @BotFather |
| `OWNER_ID` | yes | Numeric Telegram user id of the owner (admin commands, ban notices) |
| `REFERENCE_DIR` | no | Folder of reference images (`.jpg`/`.jpeg`/`.png`). Default: `reference/` next to `tg_bot.py` |
| `MATCH_THRESHOLD` | no | pHash Hamming-distance threshold, 0-64. Default: 10 |

The bot must be an admin of the group with permission to delete messages and ban users.

## Run

```bash
python tg_bot.py
```

Owner-only commands: `/start`, `/status`, `/setthreshold <N>`, `/reset`, `/banlog`.

## License

MIT, see [LICENSE](LICENSE).

---

## 繁體中文說明

Telegram 群組防洗版機器人：用感知雜湊（pHash）比對發言者大頭貼與參考圖片，距離小於等於閾值、或訊息含黑名單關鍵字時，自動刪訊息、封鎖並通知群組與擁有者。

- 設定全部走環境變數：`BOT_TOKEN`（機器人權杖）、`OWNER_ID`（擁有者 Telegram 數字 id）、`REFERENCE_DIR`（參考圖片資料夾，預設 `reference/`）、`MATCH_THRESHOLD`（比對閾值，預設 10）。
- 參考圖片不放進 repo，請自行放到 `reference/` 資料夾。
- 安裝：`pip install -r requirements.txt`；執行：`python tg_bot.py`。
- 狀態只存在記憶體，重啟後會清空。

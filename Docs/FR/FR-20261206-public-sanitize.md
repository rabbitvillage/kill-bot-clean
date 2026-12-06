# FR-20261206：公開版去敏感化（kill-bot）

## 1. 這次改了什麼
- `tg_bot.py`：參考圖片清單原本寫死四個檔名（含一個 Telegram 照片識別碼），改成讀取 `REFERENCE_DIR` 資料夾（預設 `reference/`）內所有 `.jpg/.jpeg/.png`；比對閾值改可由環境變數 `MATCH_THRESHOLD` 設定（預設仍為 10）。
- `.env.example`：移除原本填在範例裡的擁有者 Telegram id，改成只有變數名與說明，並補上 `REFERENCE_DIR`、`MATCH_THRESHOLD`。
- `README.md`：改寫成英文為主加繁體中文段落；移除主機商名稱與雲端備份路徑。
- `.gitignore`：補上 `.env.*`、虛擬環境、快取、日誌、資料庫、`reference/` 內容。
- 新增 `LICENSE`（MIT）、`reference/.gitkeep`、本 FR。

## 2. 為什麼要改
準備以全新歷史公開成新 repo，必須移除個人 id、主機與備份位置等資訊，並讓參考圖片（可能是第三方大頭貼）不進版本控管。

## 3. 修改前行為
啟動時從程式所在資料夾載入四個寫死檔名的參考圖片，缺任何一張即中止；閾值固定預設 10。

## 4. 修改後行為
啟動時載入 `REFERENCE_DIR`（預設 `reference/`）內所有圖片；資料夾不存在或沒有圖片即中止。閾值預設 10，可用 `MATCH_THRESHOLD` 覆寫。封鎖、通知、指令行為不變。

## 5. 影響檔案
`tg_bot.py`、`.env.example`、`.gitignore`、`README.md`、`LICENSE`、`reference/.gitkeep`、`Docs/FR/FR-20261206-public-sanitize.md`

## 6. 是否影響交易、下單、風控或資料判斷
不涉及交易或下單。封鎖判斷邏輯（pHash 距離 ≤ 閾值、關鍵字黑名單）不變，只改了參考圖片的載入方式；部署時需把參考圖片放進 `reference/` 資料夾，否則程式會在啟動時中止。

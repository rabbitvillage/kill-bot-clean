#!/usr/bin/env python3
"""
Telegram 大頭貼偵測封鎖機器人
偵測群組中發言者的大頭貼是否與參考圖片相似，匹配時自動刪除訊息、封鎖並踢出群組。
"""

import os
import io
import logging
from datetime import datetime

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from PIL import Image
import imagehash

# ============================================================
# 設定
# ============================================================
BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER_ID = int(os.environ["OWNER_ID"])
# 參考圖片資料夾：預設為程式旁的 reference/，可用環境變數 REFERENCE_DIR 覆寫。
# 資料夾內所有 .jpg / .jpeg / .png 都會被當成參考圖片載入。
REFERENCE_DIR = os.environ.get(
    "REFERENCE_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"),
)
REFERENCE_EXTS = (".jpg", ".jpeg", ".png")
DEFAULT_THRESHOLD = int(os.environ.get("MATCH_THRESHOLD", "10"))  # Hamming Distance 閾值，越小越嚴格

# 關鍵字黑名單（訊息中包含任一關鍵字即觸發封鎖）
BLOCKED_KEYWORDS = {"呦呦", "初高", "假钞"}

# ============================================================
# 日誌
# ============================================================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# ============================================================
# 全域狀態
# ============================================================
reference_hashes: list = []  # 參考圖片的 pHash 列表
threshold = DEFAULT_THRESHOLD
checked_users: set[int] = set()   # 已確認安全的用戶
banned_users: set[int] = set()    # 已封鎖的用戶
ban_log: list[dict] = []          # 封鎖紀錄


def load_reference_images():
    """載入所有參考圖片並計算 pHash"""
    global reference_hashes
    reference_hashes = []
    if not os.path.isdir(REFERENCE_DIR):
        logger.error(f"找不到參考圖片資料夾：{REFERENCE_DIR}")
        raise FileNotFoundError(f"找不到參考圖片資料夾：{REFERENCE_DIR}")
    paths = sorted(
        os.path.join(REFERENCE_DIR, name)
        for name in os.listdir(REFERENCE_DIR)
        if name.lower().endswith(REFERENCE_EXTS)
    )
    if not paths:
        raise FileNotFoundError(f"參考圖片資料夾內沒有圖片：{REFERENCE_DIR}")
    for path in paths:
        img = Image.open(path)
        h = imagehash.phash(img)
        reference_hashes.append(h)
        logger.info(f"參考圖片 {os.path.basename(path)} pHash: {h}")
    logger.info(f"共載入 {len(reference_hashes)} 張參考圖片")


async def get_user_photo_hash(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    """下載用戶大頭貼並計算 pHash，若無大頭貼回傳 None"""
    try:
        photos = await context.bot.get_user_profile_photos(user_id, limit=1)
        if photos.total_count == 0:
            return None

        # 取得最大尺寸的大頭貼
        photo = photos.photos[0][-1]
        file = await context.bot.get_file(photo.file_id)

        # 下載到記憶體
        buf = io.BytesIO()
        await file.download_to_memory(buf)
        buf.seek(0)

        img = Image.open(buf)
        return imagehash.phash(img)
    except Exception as e:
        logger.warning(f"無法取得用戶 {user_id} 的大頭貼: {e}")
        return None


async def execute_ban(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int, chat_id: int, reason: str = "可疑大頭貼"):
    """執行封鎖流程：刪除訊息 → ban → 紀錄"""
    username = update.effective_user.username or update.effective_user.first_name or str(user_id)

    # 1. 刪除觸發的訊息
    try:
        await update.message.delete()
        logger.info(f"已刪除用戶 {username} ({user_id}) 的訊息")
    except Exception as e:
        logger.warning(f"刪除訊息失敗: {e}")

    # 2. 封鎖用戶（永久 ban）
    try:
        await context.bot.ban_chat_member(chat_id, user_id)
        logger.info(f"已封鎖用戶 {username} ({user_id})")
    except Exception as e:
        logger.error(f"封鎖用戶失敗: {e}")
        return

    # 3. 更新狀態
    banned_users.add(user_id)
    checked_users.discard(user_id)
    ban_log.append({
        "user_id": user_id,
        "username": username,
        "chat_id": chat_id,
        "time": datetime.now().isoformat(),
        "reason": reason,
    })

    # 4. 通知群組
    try:
        await context.bot.send_message(
            chat_id,
            f"🚫 用戶 {username} (ID: {user_id}) 已被封鎖並移出群組。\n原因：{reason}",
        )
    except Exception as e:
        logger.warning(f"發送通知失敗: {e}")

    # 5. 私訊通知主人
    try:
        await context.bot.send_message(
            OWNER_ID,
            f"⚠️ 封鎖通知\n"
            f"用戶：{username}\n"
            f"ID：{user_id}\n"
            f"群組：{chat_id}\n"
            f"原因：{reason}\n"
            f"時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        )
    except Exception as e:
        logger.warning(f"通知主人失敗: {e}")


# ============================================================
# Handlers
# ============================================================

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """監聽群組訊息，檢查發言者大頭貼"""
    if not update.message or not update.effective_user:
        return

    user_id = update.effective_user.id
    chat_id = update.effective_chat.id

    # 跳過主人
    if user_id == OWNER_ID:
        return

    # 跳過 Bot 自己
    if user_id == context.bot.id:
        return

    # 已封鎖的用戶 → 直接刪訊息
    if user_id in banned_users:
        try:
            await update.message.delete()
        except Exception:
            pass
        return

    # 關鍵字檢查（對所有用戶，包括已確認安全的用戶）
    msg_text = (update.message.text or "") + (update.message.caption or "")
    for keyword in BLOCKED_KEYWORDS:
        if keyword in msg_text:
            logger.warning(f"⚠️ 用戶 {user_id} 訊息包含封鎖關鍵字「{keyword}」，執行封鎖...")
            await execute_ban(update, context, user_id, chat_id, reason=f"訊息包含封鎖關鍵字「{keyword}」")
            return

    # 已確認安全的用戶 → 跳過（僅限大頭貼檢查）
    if user_id in checked_users:
        return

    # 第一次見到這個用戶 → 檢查大頭貼
    logger.info(f"檢查用戶 {user_id} 的大頭貼...")
    user_hash = await get_user_photo_hash(user_id, context)

    if user_hash is None:
        # 沒有大頭貼，視為安全
        checked_users.add(user_id)
        logger.info(f"用戶 {user_id} 無大頭貼，標記為安全")
        return

    # 逐一比對所有參考圖片
    min_distance = 999
    for ref_hash in reference_hashes:
        distance = ref_hash - user_hash
        if distance < min_distance:
            min_distance = distance
        logger.info(f"用戶 {user_id} 大頭貼 pHash: {user_hash}, 與參考距離: {distance}, 閾值: {threshold}")
        if distance <= threshold:
            # 匹配！執行封鎖
            logger.warning(f"⚠️ 用戶 {user_id} 大頭貼匹配！距離: {distance}，執行封鎖...")
            await execute_ban(update, context, user_id, chat_id)
            return

    # 所有參考圖片都不匹配 → 安全
    checked_users.add(user_id)
    logger.info(f"用戶 {user_id} 大頭貼安全，最小距離: {min_distance}")


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """啟動指令"""
    if update.effective_user.id != OWNER_ID:
        return

    await update.message.reply_text(
        "🤖 大頭貼偵測機器人已啟動！\n\n"
        "指令列表：\n"
        "  /status — 查看狀態\n"
        "  /setthreshold <N> — 設定閾值\n"
        "  /reset — 清除快取重新檢查\n"
        "  /banlog — 查看封鎖紀錄"
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """查看機器人狀態"""
    if update.effective_user.id != OWNER_ID:
        return

    await update.message.reply_text(
        f"📊 機器人狀態\n"
        f"  參考圖片數量: {len(reference_hashes)}\n"
        f"  匹配閾值: {threshold}\n"
        f"  已檢查安全用戶: {len(checked_users)}\n"
        f"  已封鎖用戶: {len(banned_users)}\n"
        f"  封鎖紀錄: {len(ban_log)} 筆"
    )


async def cmd_set_threshold(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """設定匹配閾值"""
    global threshold

    if update.effective_user.id != OWNER_ID:
        return

    if not context.args:
        await update.message.reply_text(f"目前閾值: {threshold}\n用法: /setthreshold <數字>")
        return

    try:
        new_val = int(context.args[0])
        if new_val < 0 or new_val > 64:
            await update.message.reply_text("閾值必須在 0-64 之間")
            return
        threshold = new_val
        await update.message.reply_text(f"✅ 閾值已設定為 {threshold}")
    except ValueError:
        await update.message.reply_text("請輸入有效的數字")


async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """清除快取，重新檢查所有用戶"""
    if update.effective_user.id != OWNER_ID:
        return

    checked_users.clear()
    await update.message.reply_text("✅ 已清除快取，將重新檢查所有用戶的大頭貼")


async def cmd_banlog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """查看封鎖紀錄"""
    if update.effective_user.id != OWNER_ID:
        return

    if not ban_log:
        await update.message.reply_text("📋 尚無封鎖紀錄")
        return

    lines = ["📋 封鎖紀錄：\n"]
    for i, record in enumerate(ban_log[-20:], 1):  # 最多顯示最近 20 筆
        lines.append(
            f"{i}. {record['username']} (ID: {record['user_id']})\n"
            f"   群組: {record['chat_id']}\n"
            f"   時間: {record['time']}"
        )
    await update.message.reply_text("\n".join(lines))


# ============================================================
# 主程式
# ============================================================

def main():
    """啟動 Bot"""
    # 載入參考圖片
    load_reference_images()
    logger.info("✅ 所有參考圖片載入完成")

    # 建立 Bot
    app = Application.builder().token(BOT_TOKEN).build()

    # 註冊指令
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("setthreshold", cmd_set_threshold))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("banlog", cmd_banlog))

    # 監聽所有群組訊息（文字、圖片、貼圖等）
    app.add_handler(MessageHandler(
        filters.ALL & ~filters.COMMAND & filters.ChatType.GROUPS,
        on_message,
    ))

    logger.info("🤖 Bot 已啟動，開始監聽...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

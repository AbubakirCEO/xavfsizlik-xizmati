
import os
import re
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiohttp import web
from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    ChatMemberUpdated,
    ChatPermissions
)
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.webhook.aiohttp_server import (
    SimpleRequestHandler,
    setup_application
)

import database as db
from gemini import analyze_message


# ==================================================
# CONFIGURATION
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
CEO_ID = 847670656

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
RENDER_URL = os.getenv("RENDER_EXTERNAL_URL")
PORT = int(os.getenv("PORT", "10000"))

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi")

if not WEBHOOK_SECRET:
    raise RuntimeError("WEBHOOK_SECRET topilmadi")

if not RENDER_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL topilmadi")


# ==================================================
# LOGGER
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("GAB-X-GUARD")


# ==================================================
# BOT
# ==================================================

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
router = Router()

dp.include_router(router)

GROUP_TYPES = {
    ChatType.GROUP,
    ChatType.SUPERGROUP
}

LINK_PATTERN = re.compile(
    r"(https?://|www\.|t\.me/|telegram\.me/)",
    re.IGNORECASE
)


# ==================================================
# PERMISSIONS
# ==================================================

def is_ceo(user_id):
    return user_id == CEO_ID


def is_global_admin(user_id):
    return db.is_global_admin(user_id)


async def is_local_admin(chat_id, user_id):
    try:
        member = await bot.get_chat_member(
            chat_id,
            user_id
        )

        return member.status in (
            "administrator",
            "creator"
        )

    except TelegramAPIError:
        return False


async def can_manage(message):
    user = message.from_user

    if not user:
        return False

    if is_ceo(user.id):
        return True

    if is_global_admin(user.id):
        return True

    if message.chat.type in GROUP_TYPES:
        return await is_local_admin(
            message.chat.id,
            user.id
        )

    return False


async def require_manager(message):
    if not await can_manage(message):
        await message.answer(
            "Sizda bu amalni bajarish huquqi yo'q."
        )
        return False

    return True


async def require_ceo(message):
    if not message.from_user:
        return False

    if not is_ceo(message.from_user.id):
        await message.answer(
            "Bu buyruq faqat CEO uchun."
        )
        return False

    return True


# ==================================================
# NOTIFICATIONS
# ==================================================

async def notify_ceo(text):
    try:
        await bot.send_message(
            CEO_ID,
            text
        )

    except TelegramAPIError as error:
        logger.warning(
            "CEO notification failed: %s",
            error
        )


# ==================================================
# TARGET USER
# ==================================================

async def get_target(message):
    if message.reply_to_message:
        target = message.reply_to_message.from_user

        if target and not target.is_bot:
            return target.id, target.full_name

    parts = (message.text or "").split()

    if len(parts) > 1:
        if parts[1].lstrip("-").isdigit():
            return int(parts[1]), parts[1]

    await message.answer(
        "Foydalanish: buyruqni foydalanuvchining "
        "xabariga Reply qilib yuboring yoki ID yozing."
    )

    return None


# ==================================================
# SAFE MODERATION
# ==================================================

async def ensure_target_is_not_admin(chat_id, uid):
    member = await bot.get_chat_member(
        chat_id,
        uid
    )

    if member.status in ("administrator", "creator"):
        raise ValueError(
            "Administrator yoki guruh egasiga "
            "ushbu amalni bajarib bo'lmaydi."
        )


async def moderate(message, action):
    if not await require_manager(message):
        return

    target = await get_target(message)

    if not target:
        return

    uid, name = target

    try:
        await ensure_target_is_not_admin(
            message.chat.id,
            uid
        )

        if action == "ban":
            await bot.ban_chat_member(
                message.chat.id,
                uid
            )

        elif action == "unban":
            await bot.unban_chat_member(
                message.chat.id,
                uid
            )

        elif action == "mute":
            await bot.restrict_chat_member(
                message.chat.id,
                uid,
                permissions=ChatPermissions(
                    can_send_messages=False
                ),
                until_date=(
                    datetime.now(timezone.utc)
                    + timedelta(hours=1)
                )
            )

        elif action == "unmute":
            await bot.restrict_chat_member(
                message.chat.id,
                uid,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_audios=True,
                    can_send_documents=True,
                    can_send_photos=True,
                    can_send_videos=True,
                    can_send_video_notes=True,
                    can_send_voice_notes=True,
                    can_send_polls=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True
                )
            )

        elif action == "kick":
            await bot.ban_chat_member(
                message.chat.id,
                uid
            )

            await bot.unban_chat_member(
                message.chat.id,
                uid
            )

        db.log_action(
            message.chat.id,
            message.from_user.id,
            action.upper(),
            uid
        )

        await message.answer(
            f"{name}: {action.upper()} bajarildi."
        )

    except (TelegramAPIError, ValueError) as error:
        await message.answer(
            f"Amal bajarilmadi: {error}"
        )


# ==================================================
# START / HELP
# ==================================================

@router.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "XAVFSIZLIK XIZMATI\n"
        "GAB-X GUARD V1\n\n"
        "Telegram xavfsizlik va moderatsiya tizimi.\n\n"
        "O'zbek | Русский | English\n\n"
        "/help - Buyruqlar"
    )


@router.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "MODERATSIYA BUYRUQLARI\n\n"
        "/ban - Bloklash\n"
        "/unban ID - Blokdan chiqarish\n"
        "/mute - 1 soatga cheklash\n"
        "/unmute - Cheklovni olib tashlash\n"
        "/warn - Ogohlantirish\n"
        "/warnings - Ogohlantirishlar soni\n"
        "/kick - Guruhdan chiqarish\n\n"
        "CEO BUYRUQLARI\n\n"
        "/ceo - CEO paneli\n"
        "/groups - Ulangan guruhlar\n"
        "/channels - Ulangan kanallar\n"
        "/admins - Global adminlar\n"
        "/addadmin ID - Admin qo'shish\n"
        "/removeadmin ID - Adminni olib tashlash\n"
        "/globalban ID - Global bloklash\n"
        "/globalunban ID - Global blokdan chiqarish\n"
        "/logs - Faoliyat jurnali"
    )


# ==================================================
# MODERATION COMMANDS
# ==================================================

@router.message(Command("ban"))
async def ban_command(message: Message):
    await moderate(message, "ban")


@router.message(Command("unban"))
async def unban_command(message: Message):
    if not await require_manager(message):
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer(
            "Foydalanish: /unban USER_ID"
        )
        return

    uid = int(parts[1])

    try:
        await bot.unban_chat_member(
            message.chat.id,
            uid
        )

        db.log_action(
            message.chat.id,
            message.from_user.id,
            "UNBAN",
            uid
        )

        await message.answer("Blok bekor qilindi.")

    except TelegramAPIError as error:
        await message.answer(str(error))


@router.message(Command("mute"))
async def mute_command(message: Message):
    await moderate(message, "mute")


@router.message(Command("unmute"))
async def unmute_command(message: Message):
    await moderate(message, "unmute")


@router.message(Command("kick"))
async def kick_command(message: Message):
    await moderate(message, "kick")


# ==================================================
# WARNINGS
# ==================================================

@router.message(Command("warn"))
async def warn_command(message: Message):
    if not await require_manager(message):
        return

    target = await get_target(message)

    if not target:
        return

    uid, name = target

    try:
        await ensure_target_is_not_admin(
            message.chat.id,
            uid
        )

        count = db.add_warning(
            message.chat.id,
            uid
        )

        db.log_action(
            message.chat.id,
            message.from_user.id,
            "WARN",
            uid
        )

        await message.answer(
            f"{name}: {count}/3 ogohlantirish."
        )

        if count >= 3:
            await bot.restrict_chat_member(
                message.chat.id,
                uid,
                permissions=ChatPermissions(
                    can_send_messages=False
                ),
                until_date=(
                    datetime.now(timezone.utc)
                    + timedelta(hours=1)
                )
            )

            db.clear_warnings(
                message.chat.id,
                uid
            )

            await message.answer(
                "3 ta ogohlantirish. "
                "1 soatlik mute qo'llandi."
            )

    except (TelegramAPIError, ValueError) as error:
        await message.answer(str(error))


@router.message(Command("warnings"))
async def warnings_command(message: Message):
    if not await require_manager(message):
        return

    target = await get_target(message)

    if not target:
        return

    uid, name = target

    count = db.get_warnings(
        message.chat.id,
        uid
    )

    await message.answer(
        f"{name}: {count}/3 ogohlantirish."
    )


# ==================================================
# CEO PANEL
# ==================================================

@router.message(Command("ceo"))
async def ceo_command(message: Message):
    if not await require_ceo(message):
        return

    chats = db.get_chats()
    admins = db.list_global_admins()

    await message.answer(
        "XAVFSIZLIK XIZMATI\n"
        "CEO CONTROL PANEL\n\n"
        f"Ulangan chatlar: {len(chats)}\n"
        f"Global adminlar: {len(admins)}\n\n"
        "/groups\n"
        "/channels\n"
        "/admins\n"
        "/logs\n"
        "/addadmin ID\n"
        "/removeadmin ID\n"
        "/globalban ID\n"
        "/globalunban ID"
    )


# ==================================================
# GROUPS / CHANNELS
# ==================================================

@router.message(Command("groups"))
async def groups_command(message: Message):
    if not await require_ceo(message):
        return

    chats = [
        c for c in db.get_chats()
        if c["chat_type"] in ("group", "supergroup")
    ]

    if not chats:
        await message.answer("Guruhlar topilmadi.")
        return

    lines = [
        f"{c['title']} | {c['chat_id']}"
        for c in chats
    ]

    await message.answer(
        "GURUHLAR\n\n" + "\n".join(lines[:50])
    )


@router.message(Command("channels"))
async def channels_command(message: Message):
    if not await require_ceo(message):
        return

    chats = [
        c for c in db.get_chats()
        if c["chat_type"] == "channel"
    ]

    if not chats:
        await message.answer("Kanallar topilmadi.")
        return

    lines = [
        f"{c['title']} | {c['chat_id']}"
        for c in chats
    ]

    await message.answer(
        "KANALLAR\n\n" + "\n".join(lines[:50])
    )


# ==================================================
# GLOBAL ADMINS
# ==================================================

@router.message(Command("addadmin"))
async def addadmin_command(message: Message):
    if not await require_ceo(message):
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer(
            "Foydalanish: /addadmin USER_ID"
        )
        return

    uid = int(parts[1])

    if uid == CEO_ID:
        await message.answer(
            "CEO alohida vakolatga ega."
        )
        return

    db.add_global_admin(uid)

    await message.answer(
        f"{uid} global admin qilindi."
    )


@router.message(Command("removeadmin"))
async def removeadmin_command(message: Message):
    if not await require_ceo(message):
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer(
            "Foydalanish: /removeadmin USER_ID"
        )
        return

    uid = int(parts[1])

    db.remove_global_admin(uid)

    await message.answer(
        f"{uid} global adminlikdan olindi."
    )


@router.message(Command("admins"))
async def admins_command(message: Message):
    if not await require_ceo(message):
        return

    rows = db.list_global_admins()

    if not rows:
        await message.answer(
            "Global adminlar ro'yxati bo'sh."
        )
        return

    text = "\n".join(
        str(row["user_id"])
        for row in rows
    )

    await message.answer(
        "GLOBAL ADMİNLAR\n\n" + text
    )


# ==================================================
# GLOBAL BAN
# ==================================================

async def global_action(uid, action):
    results = []

    for chat in db.get_chats():
        chat_id = chat["chat_id"]

        try:
            if action == "ban":
                await bot.ban_chat_member(
                    chat_id,
                    uid
                )
            else:
                await bot.unban_chat_member(
                    chat_id,
                    uid
                )

            results.append(
                f"{chat['title']}: OK"
            )

        except TelegramAPIError:
            results.append(
                f"{chat['title']}: bajarilmadi"
            )

        await asyncio.sleep(0.1)

    return results


@router.message(Command("globalban"))
async def globalban_command(message: Message):
    if not await require_ceo(message):
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer(
            "Foydalanish: /globalban USER_ID"
        )
        return

    uid = int(parts[1])

    results = await global_action(uid, "ban")

    await message.answer(
        "GLOBAL BAN NATIJASI\n\n"
        + "\n".join(results[:50])
    )


@router.message(Command("globalunban"))
async def globalunban_command(message: Message):
    if not await require_ceo(message):
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer(
            "Foydalanish: /globalunban USER_ID"
        )
        return

    uid = int(parts[1])

    results = await global_action(uid, "unban")

    await message.answer(
        "GLOBAL UNBAN NATIJASI\n\n"
        + "\n".join(results[:50])
    )


# ==================================================
# ACTIVITY LOGS
# ==================================================

@router.message(Command("logs"))
async def logs_command(message: Message):
    if not await require_ceo(message):
        return

    rows = db.get_logs(20)

    if not rows:
        await message.answer("Jurnal bo'sh.")
        return

    lines = []

    for row in rows:
        lines.append(
            f"{row['action']} | "
            f"Chat: {row['chat_id']} | "
            f"Admin: {row['actor_id']} | "
            f"User: {row['target_id']}"
        )

    await message.answer(
        "FAOLIYAT JURNALI\n\n"
        + "\n".join(lines)
    )


# ==================================================
# CHAT CONNECTION EVENTS
# ==================================================

@router.my_chat_member()
async def connection_event(event: ChatMemberUpdated):
    chat = event.chat
    status = event.new_chat_member.status

    if status in ("member", "administrator"):
        db.save_chat(chat)

        await notify_ceo(
            "YANGI CHAT ULANISHI\n\n"
            f"Nomi: {chat.title}\n"
            f"Turi: {chat.type}\n"
            f"ID: {chat.id}\n"
            f"Bot holati: {status}"
        )

    elif status in ("left", "kicked"):
        db.remove_chat(chat.id)

        await notify_ceo(
            f"BOT CHATDAN CHIQARILDI\n"
            f"Nomi: {chat.title}\n"
            f"ID: {chat.id}"
        )


# ==================================================
# GROUP SECURITY
# ==================================================

@router.message(F.chat.type.in_(GROUP_TYPES))
async def group_security(message: Message):
    user = message.from_user

    if not user or user.is_bot:
        return

    text = message.text or message.caption or ""

    if not text:
        return

    if text.startswith("/"):
        return

    if await is_local_admin(
        message.chat.id,
        user.id
    ):
        return

    if LINK_PATTERN.search(text):
        try:
            await bot.delete_message(
                message.chat.id,
                message.message_id
            )

            await message.answer(
                "Xavfsizlik xizmati: "
                "ruxsatsiz havola aniqlandi."
            )

            db.log_action(
                message.chat.id,
                0,
                "LINK_REMOVED",
                user.id
            )

        except TelegramAPIError:
            pass

        return

    verdict = await analyze_message(text)

    if verdict in ("SPAM", "ABUSE"):
        try:
            await bot.delete_message(
                message.chat.id,
                message.message_id
            )

            await message.answer(
                f"Gemini AI: {verdict} aniqlandi."
            )

            db.log_action(
                message.chat.id,
                0,
                verdict,
                user.id
            )

            await notify_ceo(
                "AI MODERATSIYA\n"
                f"Chat: {message.chat.title}\n"
                f"User ID: {user.id}\n"
                f"Natija: {verdict}"
            )

        except TelegramAPIError:
            pass


# ==================================================
# CHANNEL POSTS
# ==================================================

@router.channel_post()
async def channel_security(message: Message):
    text = message.text or message.caption or ""

    if not text:
        return

    if LINK_PATTERN.search(text):
        try:
            await bot.delete_message(
                message.chat.id,
                message.message_id
            )

            await notify_ceo(
                "KANAL POSTI O'CHIRILDI\n"
                f"Kanal: {message.chat.title}"
            )

        except TelegramAPIError:
            pass


# ==================================================
# WEBHOOK
# ==================================================

async def main():
    db.init_db()

    app = web.Application()

    async def health(request):
        return web.json_response({
            "status": "healthy",
            "app": "XAVFSIZLIK XIZMATI",
            "version": "1.0.0"
        })

    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        secret_token=WEBHOOK_SECRET
    ).register(
        app,
        path="/telegram/webhook"
    )

    setup_application(
        app,
        dp,
        bot=bot
    )

    await bot.set_webhook(
        url=f"{RENDER_URL}/telegram/webhook",
        secret_token=WEBHOOK_SECRET,
        allowed_updates=dp.resolve_used_update_types()
    )

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(
        runner,
        "0.0.0.0",
        PORT
    )

    await site.start()

    logger.info(
        "XAVFSIZLIK XIZMATI ishga tushdi"
    )

    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())

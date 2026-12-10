
import os
import asyncio
import re
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import Command
from aiogram.types import Message, ChatMemberUpdated, ChatPermissions
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError

import database as db
from gemini import analyze_message

BOT_TOKEN = os.getenv("BOT_TOKEN")
CEO_ID = 847670656

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN Environment Variable topilmadi")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
router = Router()
dp.include_router(router)

URL_PATTERN = re.compile(
    r"(https?://|www\.|t\.me/|telegram\.me/)",
    re.IGNORECASE
)

GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}

def is_ceo(user_id):
    return user_id == CEO_ID

async def is_local_admin(chat_id, user_id):
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except TelegramAPIError:
        return False

async def can_manage(message):
    user = message.from_user
    if not user:
        return False

    if is_ceo(user.id) or db.is_global_admin(user.id):
        return True

    if message.chat.type in GROUP_TYPES:
        return await is_local_admin(message.chat.id, user.id)

    return False

async def require_manager(message):
    if not await can_manage(message):
        await message.answer(
            "Bu buyruq uchun administrator huquqi kerak."
        )
        return False
    return True

async def require_ceo(message):
    if not message.from_user or not is_ceo(message.from_user.id):
        await message.answer("Bu buyruq faqat CEO uchun.")
        return False
    return True

async def notify_ceo(text):
    try:
        await bot.send_message(CEO_ID, text)
    except TelegramAPIError:
        pass

async def get_target(message):
    if message.reply_to_message:
        return message.reply_to_message.from_user

    parts = (message.text or "").split()
    if len(parts) > 1 and parts[1].lstrip("-").isdigit():
        return int(parts[1])

    await message.answer(
        "Foydalanuvchining xabariga Reply qiling "
        "yoki ID raqamini yozing."
    )
    return None

def target_id(target):
    return target if isinstance(target, int) else target.id

def target_name(target):
    return str(target) if isinstance(target, int) else target.full_name

async def delete_and_report(message, reason):
    try:
        await bot.delete_message(
            message.chat.id, message.message_id
        )
        await message.answer(reason)
    except TelegramAPIError:
        pass

@router.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "XAVFSIZLIK XIZMATI\n"
        "GAB-X GUARD V1\n\n"
        "Telegram guruh va kanallari xavfsizligi.\n"
        "Tillar: O'zbek | Русский | English\n\n"
        "/help — buyruqlar"
    )

@router.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "MODERATSIYA\n"
        "/ban — bloklash (Reply)\n"
        "/unban ID — blokdan chiqarish\n"
        "/mute — 1 soatga cheklash (Reply)\n"
        "/unmute — cheklovni olish (Reply)\n"
        "/warn — ogohlantirish (Reply)\n"
        "/warnings — ogohlantirish soni (Reply)\n"
        "/kick — guruhdan chiqarish (Reply)\n\n"
        "CEO BUYRUQLARI\n"
        "/ceo — CEO paneli\n"
        "/groups — barcha ulanishlar\n"
        "/globalban ID — barcha guruhlarda bloklash\n"
        "/globalunban ID — global blokni bekor qilish\n"
        "/addadmin ID — global admin qo'shish\n"
        "/removeadmin ID — global adminni olish\n"
        "/admins — global adminlar\n"
        "/logs — oxirgi hodisalar"
    )

@router.message(Command("ban"))
async def ban_user(message: Message):
    if not await require_manager(message):
        return
    target = await get_target(message)
    if not target:
        return
    uid = target_id(target)
    try:
        await bot.ban_chat_member(message.chat.id, uid)
        db.log_action(message.chat.id, message.from_user.id, "BAN", uid)
        await message.answer(f"{target_name(target)} bloklandi.")
    except TelegramAPIError as e:
        await message.answer(f"Bloklash bajarilmadi: {e}")

@router.message(Command("unban"))
async def unban_user(message: Message):
    if not await require_manager(message):
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].lstrip("-").isdigit():
        await message.answer("Foydalanish: /unban USER_ID")
        return
    uid = int(parts[1])
    try:
        await bot.unban_chat_member(message.chat.id, uid)
        db.log_action(message.chat.id, message.from_user.id, "UNBAN", uid)
        await message.answer("Blok bekor qilindi.")
    except TelegramAPIError as e:
        await message.answer(f"Xatolik: {e}")

@router.message(Command("mute"))
async def mute_user(message: Message):
    if not await require_manager(message):
        return
    target = await get_target(message)
    if not target:
        return
    uid = target_id(target)
    try:
        await bot.restrict_chat_member(
            message.chat.id,
            uid,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=datetime.now(timezone.utc) + timedelta(hours=1)
        )
        db.log_action(message.chat.id, message.from_user.id, "MUTE", uid)
        await message.answer(f"{target_name(target)} 1 soatga mute qilindi.")
    except TelegramAPIError as e:
        await message.answer(f"Mute bajarilmadi: {e}")

@router.message(Command("unmute"))
async def unmute_user(message: Message):
    if not await require_manager(message):
        return
    target = await get_target(message)
    if not target:
        return
    uid = target_id(target)
    try:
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
        db.log_action(message.chat.id, message.from_user.id, "UNMUTE", uid)
        await message.answer("Mute bekor qilindi.")
    except TelegramAPIError as e:
        await message.answer(f"Xatolik: {e}")

@router.message(Command("warn"))
async def warn_user(message: Message):
    if not await require_manager(message):
        return
    target = await get_target(message)
    if not target:
        return
    uid = target_id(target)
    count = db.add_warning(message.chat.id, uid)
    db.log_action(message.chat.id, message.from_user.id, "WARN", uid)

    await message.answer(
        f"{target_name(target)}: {count}/3 ogohlantirish."
    )

    if count >= 3:
        try:
            await bot.restrict_chat_member(
                message.chat.id,
                uid,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=datetime.now(timezone.utc) + timedelta(hours=1)
            )
            db.clear_warnings(message.chat.id, uid)
            await message.answer("3 ta ogohlantirish. 1 soatlik mute.")
        except TelegramAPIError:
            await message.answer("Avtomatik mute bajarilmadi.")

@router.message(Command("warnings"))
async def warnings_user(message: Message):
    if not await require_manager(message):
        return
    target = await get_target(message)
    if not target:
        return
    uid = target_id(target)
    count = db.get_warnings(message.chat.id, uid)
    await message.answer(f"Ogohlantirishlar: {count}/3")

@router.message(Command("kick"))
async def kick_user(message: Message):
    if not await require_manager(message):
        return
    target = await get_target(message)
    if not target:
        return
    uid = target_id(target)
    try:
        await bot.ban_chat_member(message.chat.id, uid)
        await bot.unban_chat_member(message.chat.id, uid)
        db.log_action(message.chat.id, message.from_user.id, "KICK", uid)
        await message.answer("Foydalanuvchi guruhdan chiqarildi.")
    except TelegramAPIError as e:
        await message.answer(f"Xatolik: {e}")

# CEO paneli
@router.message(Command("ceo"))
async def ceo_panel(message: Message):
    if not await require_ceo(message):
        return
    chats = db.get_chats()
    admins = db.list_global_admins()
    await message.answer(
        "XAVFSIZLIK XIZMATI — CEO PANEL\n\n"
        f"Ulangan chatlar: {len(chats)}\n"
        f"Global adminlar: {len(admins)}\n\n"
        "/groups — ulanishlar\n"
        "/admins — adminlar\n"
        "/logs — faoliyat tarixi\n"
        "/globalban ID — global bloklash\n"
        "/globalunban ID — global blokni bekor qilish\n"
        "/addadmin ID — admin qo'shish\n"
        "/removeadmin ID — adminni olib tashlash"
    )

@router.message(Command("groups"))
async def groups(message: Message):
    if not await require_ceo(message):
        return
    chats = db.get_chats()
    if not chats:
        await message.answer("Hozircha ulanish yo'q.")
        return
    lines = [
        f"{c['title']} | {c['chat_type']} | {c['chat_id']}"
        for c in chats
    ]
    await message.answer("ULANGAN CHATLAR\n\n" + "\n".join(lines))

@router.message(Command("addadmin"))
async def add_admin(message: Message):
    if not await require_ceo(message):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /addadmin USER_ID")
        return
    uid = int(parts[1])
    if uid == CEO_ID:
        await message.answer("CEO alohida huquqqa ega.")
        return
    db.add_global_admin(uid)
    await message.answer(f"{uid} global admin qilindi.")

@router.message(Command("removeadmin"))
async def remove_admin(message: Message):
    if not await require_ceo(message):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /removeadmin USER_ID")
        return
    uid = int(parts[1])
    db.remove_global_admin(uid)
    await message.answer(f"{uid} global adminlikdan olindi.")

@router.message(Command("admins"))
async def admins(message: Message):
    if not await require_ceo(message):
        return
    rows = db.list_global_admins()
    text = "\n".join(str(r["user_id"]) for r in rows)
    await message.answer("GLOBAL ADMINLAR\n" + (text or "Hozircha yo'q."))

@router.message(Command("globalban"))
async def global_ban(message: Message):
    if not await require_ceo(message):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer("Foydalanish: /globalban USER_ID")
        return
    uid = int(parts[1])
    results = []
    for chat in db.get_chats():
        try:
            await bot.ban_chat_member(chat["chat_id"], uid)
            results.append(f"{chat['title']}: OK")
        except TelegramAPIError:
            results.append(f"{chat['title']}: huquq yoki chat mavjud emas")
    await message.answer(
        "GLOBAL BAN NATIJASI\n" + "\n".join(results[:50])
    )

@router.message(Command("globalunban"))
async def global_unban(message: Message):
    if not await require_ceo(message):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].lstrip("-").isdigit():
        await message.answer("Foydalanish: /globalunban USER_ID")
        return
    uid = int(parts[1])
    results = []
    for chat in db.get_chats():
        try:
            await bot.unban_chat_member(chat["chat_id"], uid)
            results.append(f"{chat['title']}: OK")
        except TelegramAPIError:
            results.append(f"{chat['title']}: bajarilmadi")
    await message.answer(
        "GLOBAL UNBAN NATIJASI\n" + "\n".join(results[:50])
    )

@router.message(Command("logs"))
async def logs(message: Message):
    if not await require_ceo(message):
        return
    rows = db.get_logs()
    if not rows:
        await message.answer("Hozircha jurnal bo'sh.")
        return
    lines = [
        f"{r['action']} | chat {r['chat_id']} | "
        f"actor {r['actor_id']} | target {r['target_id']}"
        for r in rows
    ]
    await message.answer("OXIRGI HODISALAR\n\n" + "\n".join(lines))

# Bot qo'shilgan yoki huquqlari o'zgargan chat
@router.my_chat_member()
async def chat_connection(event: ChatMemberUpdated):
    new_status = event.new_chat_member.status
    chat = event.chat

    if new_status in ("member", "administrator"):
        db.save_chat(chat)
        await notify_ceo(
            "YANGI ULANISH / HOLAT O'ZGARDI\n"
            f"Nomi: {chat.title or 'Nomsiz'}\n"
            f"Turi: {chat.type}\n"
            f"ID: {chat.id}\n"
            f"Bot holati: {new_status}"
        )
    elif new_status in ("left", "kicked"):
        db.remove_chat(chat.id)
        await notify_ceo(
            f"Bot chatdan chiqarildi: {chat.title or chat.id}"
        )

# Guruhdagi reklama va AI filtri
@router.message(F.chat.type.in_(GROUP_TYPES))
async def group_security(message: Message):
    user = message.from_user
    if not user or user.is_bot:
        return

    if message.text and message.text.startswith("/"):
        return

    if await is_local_admin(message.chat.id, user.id):
        return

    text = message.text or message.caption or ""
    if not text:
        return

    if URL_PATTERN.search(text):
        await delete_and_report(
            message,
            "Ruxsatsiz havola yoki reklama aniqlandi."
        )
        return

    verdict = await analyze_message(text)

    if verdict in ("SPAM", "ABUSE"):
        await delete_and_report(
            message,
            "Gemini AI: qoidaga zid xabar aniqlandi."
        )
        await notify_ceo(
            f"AI MODERATSIYA\nChat: {message.chat.title}\n"
            f"User ID: {user.id}\nNatija: {verdict}"
        )

# Kanaldagi yangi postlar
@router.channel_post()
async def channel_security(message: Message):
    text = message.text or message.caption or ""
    if not text:
        return

    if URL_PATTERN.search(text):
        try:
            await bot.delete_message(
                message.chat.id, message.message_id
            )
            await notify_ceo(
                f"Kanal posti o'chirildi: {message.chat.title}"
            )
        except TelegramAPIError:
            await notify_ceo(
                f"Kanal postini o'chirish imkoni bo'lmadi: "
                f"{message.chat.title}"
            )

async def main():
    db.init_db()
    print("XAVFSIZLIK XIZMATI ishga tushdi.")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

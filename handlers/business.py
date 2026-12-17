"""Multi-tenant Telegram Business message and deletion handlers."""
from __future__ import annotations

import logging
from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, BusinessMessagesDeleted, InlineKeyboardMarkup, InlineKeyboardButton

from database import (
    get_connection_owner, ensure_connection_settings, get_connection_settings,
    get_connection_faq, archive_business_message, mark_disclosure_once,
    mark_message_deleted, create_pending,
)
from services.answer_engine import generate_local_reply

logger = logging.getLogger("javobbot.business")
router = Router(name="business-multi-tenant")


def _media(message: Message) -> tuple[str, str | None, str]:
    kind = message.content_type
    file_id = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.video:
        file_id = message.video.file_id
    elif message.document:
        file_id = message.document.file_id
    elif message.audio:
        file_id = message.audio.file_id
    elif message.voice:
        file_id = message.voice.file_id
    elif message.video_note:
        file_id = message.video_note.file_id
    elif message.animation:
        file_id = message.animation.file_id
    elif message.sticker:
        file_id = message.sticker.file_id
    elif message.video:
        file_id = message.video.file_id
    content = message.text or message.caption or f"[{kind}]"
    return kind, file_id, content


async def _notify_owner(bot: Bot, owner_id: int, message: Message,
                        sender_name: str, sender_username: str | None) -> None:
    username = f"@{sender_username}" if sender_username else "username yo'q"
    header = (f"📩 Yangi Business xabari\n"
              f"👤 {sender_name} ({username})\n"
              f"🆔 Chat: {message.chat.id}\n"
              f"📦 Turi: {message.content_type}")
    try:
        await bot.send_message(owner_id, header, parse_mode=None)
        if message.text:
            await bot.send_message(owner_id, message.text[:4000], parse_mode=None)
        elif message.photo:
            await bot.send_photo(owner_id, message.photo[-1].file_id, caption=message.caption)
        elif message.video:
            await bot.send_video(owner_id, message.video.file_id, caption=message.caption)
        elif message.document:
            await bot.send_document(owner_id, message.document.file_id, caption=message.caption)
        elif message.audio:
            await bot.send_audio(owner_id, message.audio.file_id, caption=message.caption)
        elif message.voice:
            await bot.send_voice(owner_id, message.voice.file_id, caption=message.caption)
        elif message.animation:
            await bot.send_animation(owner_id, message.animation.file_id, caption=message.caption)
        elif message.video_note:
            await bot.send_video_note(owner_id, message.video_note.file_id)
        elif message.sticker:
            await bot.send_sticker(owner_id, message.sticker.file_id)
        else:
            await bot.copy_message(
                chat_id=owner_id, from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
    except TelegramAPIError:
        logger.exception("Business owner %s ga xabar nusxasini yuborib bo'lmadi", owner_id)



@router.business_message()
async def handle_business_message(message: Message, bot: Bot) -> None:
    connection_id = message.business_connection_id
    if not connection_id or message.chat.type != "private":
        return
    if getattr(message, "sender_business_bot", None):
        return

    try:
        owner_id = await get_connection_owner(connection_id)
        if not owner_id:
            logger.warning("Ulanish topilmadi yoki o'chirilgan: %s", connection_id)
            return
        if message.from_user and message.from_user.id == owner_id:
            return

        settings = await ensure_connection_settings(connection_id, owner_id)
        sender = message.from_user
        sender_name = (sender.full_name if sender else message.chat.full_name) or "Noma'lum"
        sender_username = sender.username if sender else None
        content_type, file_id, content = _media(message)

        await archive_business_message(
            connection_id, message.chat.id, message.message_id,
            sender.id if sender else None, sender_name, sender_username,
            content_type, content, file_id, message.caption,
        )
        # Owner gets the original incoming content independently of whether auto-reply is on.
        await _notify_owner(bot, owner_id, message, sender_name, sender_username)

        settings = await get_connection_settings(connection_id)
        if not settings.get("auto_reply_enabled", True):
            return

        is_first = await mark_disclosure_once(connection_id, message.chat.id)
        first_enabled = settings.get("first_reply_enabled", True)
        faq_items = await get_connection_faq(connection_id, owner_id)
        result = generate_local_reply(
            text=content,
            first_name=sender.first_name if sender else None,
            first_reply_text=settings.get("first_reply_text") or "",
            is_first_message=bool(is_first and first_enabled),
            faq_items=faq_items,
        )

        if result["needs_approval"]:
            pending_id = await create_pending(
                connection_id, message.chat.id, sender.id if sender else None,
                sender_name, sender_username, content, result["reply"],
            )
            try:
                await bot.send_message(
                    owner_id,
                    f"⚠️ <b>Javob egasi ko'rib chiqishi kerak</b>\n"
                    f"Sabab: {result['reason']}\n"
                    f"Navbat raqami: #{pending_id}",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(text="✅ Javobni yuborish", callback_data=f"approve:{pending_id}"),
                        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject:{pending_id}"),
                    ]]),
                    parse_mode=None,
                )
            except TelegramAPIError:
                logger.exception("Tasdiq xabari egasiga yuborilmadi")
            # Noma'lum savol javobsiz qolmasin: egasiga tasdiqqa yuborilganini
            # mijozga darhol, xavfsiz tarzda bildiramiz.
            await bot.send_message(
                chat_id=message.chat.id,
                text=f"Xabaringizni oldim, {sender.first_name if sender and sender.first_name else 'rahmat'}. Aniq javob berish uchun akkaunt egasi bilan tekshiryapman. Tez orada sizga javob qaytaramiz.",
                business_connection_id=connection_id,
                parse_mode=None,
            )
            return

        await bot.send_message(
            chat_id=message.chat.id,
            text=result["reply"],
            business_connection_id=connection_id,
            parse_mode=None,
        )
    except Exception:
        logger.exception("Business message processing failed for connection=%s", connection_id)


async def _send_archived_media(bot: Bot, owner_id: int, archived: dict) -> None:
    file_id = archived.get("file_id")
    kind = archived.get("content_type")
    caption = archived.get("caption") or "Arxivlangan media"
    if not file_id:
        return
    methods = {
        "photo": bot.send_photo, "video": bot.send_video,
        "document": bot.send_document, "audio": bot.send_audio,
        "voice": bot.send_voice, "animation": bot.send_animation,
        "video_note": bot.send_video_note, "sticker": bot.send_sticker,
    }
    method = methods.get(kind)
    if method:
        if kind in {"video_note", "sticker"}:
            await method(chat_id=owner_id, **({"video_note": file_id} if kind == "video_note" else {"sticker": file_id}))
        else:
            await method(chat_id=owner_id, **{kind: file_id}, caption=caption[:900])


@router.deleted_business_messages()
async def handle_deleted_business_messages(event: BusinessMessagesDeleted, bot: Bot) -> None:
    connection_id = event.business_connection_id
    if not connection_id:
        return
    owner_id = await get_connection_owner(connection_id)
    if not owner_id:
        return
    for message_id in event.message_ids:
        try:
            archived = await mark_message_deleted(
                connection_id, event.chat.id, message_id, owner_id
            )
            if not archived:
                await bot.send_message(
                    owner_id,
                    f"🗑 <b>Xabar o'chirildi</b>\nChat: <code>{event.chat.id}</code>\n"
                    f"Xabar ID: <code>{message_id}</code>\n"
                    "Eslatma: xabar oldindan arxivlanmagan, shuning uchun matn nusxasi mavjud emas.",
                )
                continue
            sender = archived.get("sender_name") or "Noma'lum"
            await bot.send_message(
                owner_id,
                f"🗑 <b>Mijoz xabarini o'chirdi</b>\n"
                f"👤 {sender}\n"
                f"📄 <b>Asl xabar:</b>\n{(archived.get('content') or '[media]')[:3000]}\n"
                f"🆔 Xabar ID: <code>{message_id}</code>",
            )
            await _send_archived_media(bot, owner_id, archived)
        except Exception:
            logger.exception("Deleted message notification failed: %s", message_id)

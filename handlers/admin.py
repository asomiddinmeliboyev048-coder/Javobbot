"""Bot-owner-only administration panel for registered Telegram Business accounts."""
from html import escape

from aiogram import Router, F, Bot
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_ID
from database import get_admin_connections, get_admin_connection, get_admin_recent_chats

router = Router(name="admin-panel")


def _is_admin(user_id: int | None) -> bool:
    return bool(ADMIN_ID and user_id == ADMIN_ID)


def _home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Ulangan hisoblar", callback_data="adm:list:0")],
        [InlineKeyboardButton(text="📊 Umumiy statistika", callback_data="adm:stats:0")],
    ])


@router.message(Command("admin"))
async def admin_home(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    rows = await get_admin_connections()
    active = sum(1 for row in rows if row["is_enabled"])
    await message.answer(
        "🛡 JAVOBBOT — ADMIN PANEL\n\n"
        f"Jami Business ulanishlari: {len(rows)}\n"
        f"Faol ulanishlar: {active}\n"
        f"Uzilgan ulanishlar: {len(rows) - active}\n\n"
        "Kerakli bo‘limni tanlang:",
        reply_markup=_home_keyboard(),
    )


@router.message(Command("adminaccount"))
async def admin_account_lookup(message: Message, bot: Bot) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    value = (message.text or "").partition(" ")[2].strip()
    if not value.isdigit():
        await message.answer("Foydalanish: /adminaccount TELEGRAM_ID")
        return
    owner_id = int(value)
    rows = await get_admin_connection(owner_id)
    if not rows:
        await message.answer("Bu Telegram ID bo‘yicha Business ulanish topilmadi.")
        return
    await _send_account_details(message, bot, rows[0])


async def _send_account_details(target, bot: Bot, row: dict) -> None:
    username = f"@{row['owner_username']}" if row.get("owner_username") else "username yo‘q"
    name = " ".join(filter(None, [row.get("owner_first_name"), row.get("owner_last_name")])) or "Noma’lum"
    status = "Faol" if row["is_enabled"] else "Uzilgan"
    diagnostics = "Yoqilgan" if row["admin_diagnostics_enabled"] else "O‘chirilgan"
    created = row["created_at"].strftime("%d.%m.%Y %H:%M UTC") if row.get("created_at") else "Noma’lum"
    text = (
        "👤 BUSINESS HISOBI\n\n"
        f"Profil: {escape(name)}\n"
        f"Username: {escape(username)}\n"
        f"Telegram ID: <code>{row['owner_user_id']}</code>\n"
        f"Business connection ID: <code>{escape(row['connection_id'])}</code>\n"
        f"Ulangan sana: {created}\n"
        f"Holati: {status}\n"
        f"Javob berish ruxsati: {'Bor' if row['can_reply'] else 'Yo‘q'}\n"
        f"Avtojavob: {'Yoqilgan' if row.get('auto_reply_enabled') else 'O‘chirilgan'}\n"
        f"Xabarlar: {row.get('messages_count', 0)}\n"
        f"Suhbatlar: {row.get('chats_count', 0)}\n"
        f"Admin diagnostikasi: {diagnostics}"
    )
    buttons = []
    if row["admin_diagnostics_enabled"]:
        buttons.append([InlineKeyboardButton(
            text="🗂 Ruxsat berilgan xabar parchalarini ko‘rish",
            callback_data=f"adm:history:{row['owner_user_id']}"
        )])
    buttons.append([InlineKeyboardButton(text="↩️ Hisoblar ro‘yxati", callback_data="adm:list:0")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    await target.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data.startswith("adm:"))
async def admin_callbacks(callback: CallbackQuery, bot: Bot) -> None:
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q.", show_alert=True)
        return
    _, action, raw = callback.data.split(":", 2)
    if action == "list":
        rows = await get_admin_connections()
        if not rows:
            await callback.message.edit_text("Hozircha ulangan Business hisoblari yo‘q.", reply_markup=_home_keyboard())
            await callback.answer()
            return
        buttons = []
        for row in rows[:40]:
            name = " ".join(filter(None, [row.get("owner_first_name"), row.get("owner_last_name")])) or str(row["owner_user_id"])
            status = "🟢" if row["is_enabled"] else "⚪"
            label = f"{status} {name[:24]} · {row['owner_user_id']}"
            buttons.append([InlineKeyboardButton(text=label, callback_data=f"adm:detail:{row['owner_user_id']}")])
        buttons.append([InlineKeyboardButton(text="🏠 Admin bosh sahifa", callback_data="adm:home:0")])
        await callback.message.edit_text(
            f"👥 Business hisoblari: {len(rows)} ta\nBatafsil ko‘rish uchun hisobni tanlang:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )
    elif action == "detail":
        rows = await get_admin_connection(int(raw))
        if not rows:
            await callback.answer("Hisob topilmadi.", show_alert=True)
        else:
            await _send_account_details(callback.message, bot, rows[0])
            await callback.answer()
    elif action == "stats":
        rows = await get_admin_connections()
        active = sum(bool(r["is_enabled"]) for r in rows)
        messages = sum(int(r.get("messages_count") or 0) for r in rows)
        chats = sum(int(r.get("chats_count") or 0) for r in rows)
        await callback.message.edit_text(
            "📊 JAVOBBOT UMUMIY STATISTIKASI\n\n"
            f"Hisoblar: {len(rows)}\nFaol: {active}\n"
            f"Xabarlar: {messages}\nSuhbatlar: {chats}",
            reply_markup=_home_keyboard(),
        )
    elif action == "history":
        account_rows = await get_admin_connection(int(raw))
        visible = []
        for account in account_rows:
            excerpts = await get_admin_recent_chats(account["connection_id"], 10)
            visible.extend((account, item) for item in excerpts)
        if not visible:
            await callback.message.answer(
                "Xabar tarixi mavjud emas yoki hisob egasi admin diagnostikasiga ruxsat bermagan.",
                parse_mode=None,
            )
        else:
            for account, item in visible[:20]:
                role = "Mijoz" if item["role"] == "user" else "Bot"
                deleted = " · o‘chirilgan" if item.get("is_deleted") else ""
                created = item["created_at"].strftime("%d.%m.%Y %H:%M UTC")
                excerpt = escape((item.get("content") or "[matn yo‘q]")[:900])
                await callback.message.answer(
                    f"💬 <b>{role}</b>{deleted} · {created}\\n"
                    f"Chat ID: <code>{item['chat_id']}</code>\\n{excerpt}",
                    parse_mode="HTML",
                )
        await callback.answer()
    elif action == "home":
        rows = await get_admin_connections()
        active = sum(bool(r["is_enabled"]) for r in rows)
        await callback.message.edit_text(
            "🛡 JAVOBBOT — ADMIN PANEL\n\n"
            f"Jami ulanishlar: {len(rows)}\nFaol: {active}",
            reply_markup=_home_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:history:"))
async def admin_history(callback: CallbackQuery) -> None:
    # Deliberately disabled until the account owner explicitly enables support diagnostics.
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q.", show_alert=True)
        return
    await callback.answer(
        "Xabarlar tarixiga kirish hisob egasining alohida roziligini talab qiladi.",
        show_alert=True,
    )

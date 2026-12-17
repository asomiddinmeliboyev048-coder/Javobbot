"""Owner-scoped Telegram control panel for multi-tenant Business connections."""
from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from database import (
    get_owner_connections, get_connection_settings, set_connection_auto_reply, ensure_connection_settings,
    set_first_reply_text, get_connection_stats, set_owner_panel_connection, get_owner_panel_state, add_connection_faq, list_connection_faq, set_admin_diagnostics,
)

router = Router(name="owner-panel")


def _connection_keyboard(connection_id: str, auto_enabled: bool) -> InlineKeyboardMarkup:
    status = "O'chirish" if auto_enabled else "Yoqish"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🤖 Avto javob: {'ON' if auto_enabled else 'OFF'}", callback_data=f"panel:auto:{connection_id}")],
        [InlineKeyboardButton(text="📊 Statistika", callback_data=f"panel:stats:{connection_id}")],
        [InlineKeyboardButton(text="✍️ Birinchi javobni sozlash", callback_data=f"panel:first:{connection_id}")],
    ])


@router.message(CommandStart())
@router.message(Command("panel"))
async def show_panel(message: Message) -> None:
    if not message.from_user:
        return
    connections = await get_owner_connections(message.from_user.id)
    if not connections:
        await message.answer(
            "Salom! Men JavobBot AI.\n\n"
            "Boshlash uchun Telegram → Settings → Telegram Business → Chatbots bo'limidan "
            "JavobBot'ni ulang va xabarlarga javob berish ruxsatini bering. "
            "Keyin shu chatga /panel yuboring.",
            parse_mode=None,
        )
        return
    await message.answer("JavobBot boshqaruv paneli. O'zingiz boshqarmoqchi bo'lgan Business ulanishini tanlang:")
    for item in connections:
        cid = item["connection_id"]
        await ensure_connection_settings(cid, message.from_user.id)
        settings = await get_connection_settings(cid)
        enabled = settings.get("auto_reply_enabled", True)
        status = "Ulangan" if item["is_enabled"] and item["can_reply"] else "Ruxsat yoki ulanishni tekshiring"
        await message.answer(
            f"Business ulanish: {cid}\nHolat: {status}\nAvto javob: {'Yoqilgan' if enabled else 'O\'chirilgan'}",
            reply_markup=_connection_keyboard(cid, enabled),
            parse_mode=None,
        )


@router.callback_query(F.data.startswith("panel:"))
async def panel_callback(callback: CallbackQuery) -> None:
    if not callback.from_user or not callback.data:
        return
    parts = callback.data.split(":", 2)
    if len(parts) != 3:
        await callback.answer("Noto'g'ri so'rov.", show_alert=True)
        return
    action, connection_id = parts[1], parts[2]
    if not await set_owner_panel_connection(callback.from_user.id, connection_id):
        await callback.answer("Bu Business ulanish sizga tegishli emas.", show_alert=True)
        return
    await ensure_connection_settings(connection_id, callback.from_user.id)

    if action == "auto":
        settings = await get_connection_settings(connection_id)
        current = settings.get("auto_reply_enabled", True)
        saved = await set_connection_auto_reply(connection_id, callback.from_user.id, not current)
        if not saved:
            await callback.answer("Sozlama saqlanmadi. Business ulanish holatini tekshiring.", show_alert=True)
            return
        updated = await get_connection_settings(connection_id)
        await callback.message.edit_reply_markup(
            reply_markup=_connection_keyboard(connection_id, updated.get("auto_reply_enabled", True))
        )
        await callback.answer("Avto javob sozlamasi yangilandi.")
    elif action == "stats":
        stats = await get_connection_stats(connection_id)
        today = stats.get("today", {})
        text = (
            "📊 JavobBot statistikasi\n\n"
            f"Jami kiruvchi xabarlar: {stats.get('incoming', 0)}\n"
            f"Jami javoblar: {stats.get('outgoing', 0)}\n"
            f"Jami suhbatlar: {stats.get('chats', 0)}\n"
            f"O'chirilgan xabarlar: {stats.get('deleted', 0)}\n"
            f"Tasdiq kutayotganlar: {stats.get('pending', 0)}\n\n"
            f"Bugungi kiruvchi xabarlar: {today.get('incoming_messages', 0)}\n"
            f"Bugungi o'chirilgan xabarlar: {today.get('deleted_messages', 0)}"
        )
        await callback.message.answer(text, parse_mode=None)
        await callback.answer()
    elif action == "first":
        await callback.message.answer(
            "Birinchi avtomatik javob matnini quyidagi buyruq bilan yuboring:\n"
            "/firstreply Assalomu alaykum, {name}! Xabaringiz uchun rahmat.\n\n"
            "{name} mijoz profilidagi ism bilan almashtiriladi.",
            parse_mode=None,
        )
        await callback.answer("Ulanish tanlandi.")
    else:
        await callback.answer("Noma'lum amal.", show_alert=True)


@router.message(Command("firstreply"))
async def first_reply_command(message: Message) -> None:
    if not message.from_user or not message.text:
        return
    state = await get_owner_panel_state(message.from_user.id)
    if not state or not state.get("connection_id"):
        await message.answer("Avval /panel orqali Business ulanishini tanlang.")
        return
    value = message.text.partition(" ")[2].strip()
    if not value:
        await message.answer("Foydalanish: /firstreply Assalomu alaykum, {name}!")
        return
    ok = await set_first_reply_text(state["connection_id"], message.from_user.id, value)
    await message.answer("Birinchi javob matni saqlandi." if ok else "Sozlamani saqlab bo'lmadi.")


@router.message(Command("autoreply"))
async def auto_reply_command(message: Message) -> None:
    if not message.from_user or not message.text:
        return
    state = await get_owner_panel_state(message.from_user.id)
    if not state or not state.get("connection_id"):
        await message.answer("Avval /panel orqali Business ulanishini tanlang.")
        return
    value = message.text.partition(" ")[2].strip().lower()
    if value not in {"on", "off"}:
        await message.answer("Foydalanish: /autoreply on yoki /autoreply off")
        return
    enabled = value == "on"
    ok = await set_connection_auto_reply(state["connection_id"], message.from_user.id, enabled)
    if not ok:
        await message.answer("Sozlamani saqlab bo'lmadi.")
    else:
        await message.answer("Avto javob yoqildi." if enabled else "Avto javob o'chirildi.")


@router.message(Command("addfaq"))
async def add_faq_command(message: Message) -> None:
    if not message.from_user or not message.text:
        return
    state = await get_owner_panel_state(message.from_user.id)
    if not state or not state.get("connection_id"):
        await message.answer("Avval /panel orqali Business ulanishini tanlang.")
        return
    payload = message.text.partition(" ")[2]
    if "|" not in payload:
        await message.answer("Foydalanish: /addfaq Savol matni | Javob matni")
        return
    question, answer = [part.strip() for part in payload.split("|", 1)]
    if not question or not answer:
        await message.answer("Savol va javob ikkalasi ham kiritilishi kerak.")
        return
    faq_id = await add_connection_faq(
        state["connection_id"], message.from_user.id, question, answer
    )
    await message.answer(
        f"FAQ saqlandi. ID: {faq_id}" if faq_id else "FAQ saqlanmadi; ulanishni tekshiring."
    )


@router.message(Command("faqs"))
async def list_faq_command(message: Message) -> None:
    if not message.from_user:
        return
    state = await get_owner_panel_state(message.from_user.id)
    if not state or not state.get("connection_id"):
        await message.answer("Avval /panel orqali Business ulanishini tanlang.")
        return
    items = await list_connection_faq(state["connection_id"], message.from_user.id)
    if not items:
        await message.answer("Hozircha FAQ qo'shilmagan. /addfaq orqali qo'shing.")
        return
    for item in items:
        await message.answer(
            f"FAQ #{item['id']}\nSavol: {item['question']}\nJavob: {item['answer']}",
            parse_mode=None,
        )


@router.message(Command("admindiagnostics"))
async def admin_diagnostics_command(message: Message) -> None:
    """Let a Business account owner explicitly opt in/out of admin support excerpts."""
    if not message.from_user or not message.text:
        return
    state = await get_owner_panel_state(message.from_user.id)
    if not state or not state.get("connection_id"):
        await message.answer("Avval /panel orqali Business ulanishini tanlang.")
        return
    value = message.text.partition(" ")[2].strip().lower()
    if value not in {"on", "off"}:
        await message.answer(
            "Foydalanish: /admindiagnostics on yoki /admindiagnostics off\\n"
            "ON bo‘lsa, JavobBot administratori texnik yordam uchun oxirgi xabar parchalarini ko‘ra oladi. "
            "OFF bo‘lsa, xabar matnlari administrator panelida ko‘rsatilmaydi."
        )
        return
    enabled = value == "on"
    ok = await set_admin_diagnostics(state["connection_id"], message.from_user.id, enabled)
    await message.answer(
        "Admin diagnostikasi yoqildi. Administrator texnik yordam uchun xabar parchalarini ko‘ra oladi."
        if ok and enabled else
        "Admin diagnostikasi o‘chirildi. Administrator xabar matnlarini ko‘ra olmaydi."
        if ok else "Sozlamani saqlab bo‘lmadi."
    )

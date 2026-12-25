"""Admin menyusi va majburiy obuna tugmalari."""

from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                           KeyboardButtonRequestChat, ReplyKeyboardMarkup)


def admin_menu() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton("📊 Statistika", callback_data='admin:stats'),
        InlineKeyboardButton("📢 Majburiy kanallar", callback_data='admin:channels'),
        InlineKeyboardButton("📣 Reklama yuborish", callback_data='admin:ad'),
    )
    return keyboard


def back_menu() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.add(InlineKeyboardButton("⬅️ Orqaga", callback_data='admin:menu'))
    return keyboard


def channels_menu(channels) -> InlineKeyboardMarkup:
    """Har bir kanal — ro'yxatdan chiqarish tugmasi (avval so'raydi); pastda qo'shish va tozalash."""
    keyboard = InlineKeyboardMarkup(row_width=1)

    for channel in channels:
        mark = '' if channel['is_active'] else '⏸ '
        keyboard.add(InlineKeyboardButton(
            f"🗑 {mark}{channel['title']} · {channel['joined']} ta",
            callback_data=f"admin:channel_del:{channel['id']}",
        ))

    keyboard.add(InlineKeyboardButton("➕ Kanal qo'shish", callback_data='admin:channel_add'))
    if channels:
        keyboard.add(InlineKeyboardButton("🧹 Ortiqcha xabarlarni o'chirish",
                                          callback_data='admin:clean'))
    keyboard.add(InlineKeyboardButton("⬅️ Orqaga", callback_data='admin:menu'))
    return keyboard


def confirm_remove(channel_id) -> InlineKeyboardMarkup:
    """Ro'yxatdan chiqarishni tasdiqlash. `channel_del` eski xabarlarda ham bor — u faqat so'raydi."""
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton("🗑 Ha, ro'yxatdan chiqarilsin",
                             callback_data=f"admin:channel_drop:{channel_id}"),
        InlineKeyboardButton("⬅️ Yo'q, qolsin", callback_data='admin:channels'),
    )
    return keyboard


def pick_group() -> ReplyKeyboardMarkup:
    """Telegram'ning o'z oynasi: bot qo'shilgan guruhlardan birini tanlash.

    Yopiq guruhda `@nomi` yo'q, undan post forward qilib ham bo'lmaydi.
    """
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    keyboard.add(KeyboardButton("👥 Guruhni tanlash", request_chat=KeyboardButtonRequestChat(
        request_id=1, chat_is_channel=False, bot_is_member=True)))
    return keyboard


def cleaning_menu(channels) -> InlineKeyboardMarkup:
    """Qaysi guruhda «qo'shildi / chiqib ketdi» xabarlari o'chirilsin: ✅ — yoqilgan."""
    keyboard = InlineKeyboardMarkup(row_width=1)

    for channel in channels:
        enabled = bool(channel.get('clean_service'))
        keyboard.add(InlineKeyboardButton(
            f"{'✅' if enabled else '⬜️'} {channel['title']}",
            callback_data=f"admin:clean_set:{channel['id']}:{0 if enabled else 1}",
        ))

    keyboard.add(InlineKeyboardButton("⬅️ Orqaga", callback_data='admin:channels'))
    return keyboard


def ad_confirm() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        InlineKeyboardButton("✅ Yuborish", callback_data='ad:send'),
        InlineKeyboardButton("❌ Bekor qilish", callback_data='admin:menu'),
    )
    return keyboard


def ad_buttons_markup(buttons) -> InlineKeyboardMarkup:
    """Reklamaning o'z tugmalari: [{'label': ..., 'url': ...}]."""
    if not buttons:
        return None
    keyboard = InlineKeyboardMarkup(row_width=1)
    for item in buttons:
        keyboard.add(InlineKeyboardButton(item['label'], url=item['url']))
    return keyboard


def subscribe_menu(channels) -> InlineKeyboardMarkup:
    """Obuna bo'lish havolalari va «Tekshirish» tugmasi."""
    keyboard = InlineKeyboardMarkup(row_width=1)
    for channel in channels:
        if channel.get('link'):
            keyboard.add(InlineKeyboardButton(f"📢 {channel['title']}", url=channel['link']))
    keyboard.add(InlineKeyboardButton("✅ Tekshirish", callback_data='sub:check'))
    return keyboard

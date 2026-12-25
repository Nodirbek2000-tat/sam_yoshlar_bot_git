"""/admin → «Majburiy kanallar» → «Ortiqcha xabarlarni o'chirish».

Admin guruhni belgilaydi — bot o'sha guruhda «qo'shildi» va «chiqib ketdi»
xabarlarini o'zi o'chirib turadi (`utils/cleaner.py`).
"""

from aiogram import types
from aiogram.utils.exceptions import TelegramAPIError

from handlers.users.admin_panel import deny
from keyboards.inline.admin import cleaning_menu
from loader import bot, dp
from utils import site_api
from utils.cleaner import GROUP_TYPES, cleaned_chats

TEXT = ("🧹 <b>Ortiqcha xabarlarni o'chirish</b>\n\n"
        "Belgilangan guruhda «qo'shildi» va «chiqib ketdi» xabarlarini bot o'zi "
        "o'chiradi. Boshqa xabarlarga tegmaydi.\n\n"
        "Guruh nomini bossangiz yoqiladi (✅), yana bossangiz to'xtaydi (⬜️).")


async def cleaning_problem(chat_id) -> str:
    """Tozalashga nima xalaqit beradi. Hammasi joyida bo'lsa — bo'sh matn."""
    try:
        chat = await bot.get_chat(chat_id)
        member = await bot.get_chat_member(chat_id, bot.id)
    except TelegramAPIError:
        return "Bot bu guruhga kira olmadi. Botni guruhga admin qilib qo'ying."

    if chat.type not in GROUP_TYPES:
        return "Bu kanal. «Qo'shildi» va «chiqib ketdi» xabarlari faqat guruhda chiqadi."
    if not getattr(member, 'can_delete_messages', False):
        return ("Botda xabar o'chirish huquqi yo'q. Guruh sozlamalarida botga "
                "«Delete messages» huquqini bering va qayta bosing.")
    return ''


@dp.callback_query_handler(lambda call: call.data == 'admin:clean', state='*')
async def show_cleaning(call: types.CallbackQuery):
    if await deny(call):
        return

    channels = await site_api.get_channels(only_active=False)
    await call.message.edit_text(TEXT, reply_markup=cleaning_menu(channels))
    await call.answer()


@dp.callback_query_handler(lambda call: call.data.startswith('admin:clean_set:'), state='*')
async def set_cleaning(call: types.CallbackQuery):
    if await deny(call):
        return

    channel_id, value = call.data.split(':')[2:]
    enabled = value == '1'

    channels = await site_api.get_channels(only_active=False)
    channel = next((item for item in channels if str(item['id']) == channel_id), None)
    if channel is None:
        await call.answer("Guruh ro'yxatda topilmadi. Orqaga qaytib, qayta kiring.",
                          show_alert=True)
        return

    problem = await cleaning_problem(channel['chat_id']) if enabled else ''
    if problem:
        await call.answer(problem, show_alert=True)
        return

    ok, _payload = await site_api.set_channel_cleaning(channel_id, enabled)
    if not ok:
        await call.answer("Saqlab bo'lmadi. Birozdan keyin qayta bosing.", show_alert=True)
        return

    cleaned_chats.reset()
    await call.answer("Yoqildi ✅" if enabled else "To'xtatildi")

    updated = [{**item, 'clean_service': enabled} if item is channel else item
               for item in channels]
    await call.message.edit_reply_markup(cleaning_menu(updated))

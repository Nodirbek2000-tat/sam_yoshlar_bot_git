"""Belgilangan guruhlarda «qo'shildi» va «chiqib ketdi» xabarlarini o'chiradi.

`PrivateOnlyMiddleware` guruhdagi hamma narsani to'xtatadi, shuning uchun bu
undan oldin ulanishi shart. Guruhga hech qanday javob yozilmaydi.
"""

from aiogram import types
from aiogram.dispatcher.middlewares import BaseMiddleware

from utils import cleaner


class ServiceCleanerMiddleware(BaseMiddleware):
    async def on_pre_process_message(self, message: types.Message, data: dict):
        await cleaner.clean(message)

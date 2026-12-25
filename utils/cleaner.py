"""Guruhdagi «qo'shildi» va «chiqib ketdi» xabarlarini o'chirish.

Faqat `/admin` → «Majburiy kanallar» → «Ortiqcha xabarlarni o'chirish» da
belgilangan guruhlarda ishlaydi. Odamlar yozgan xabarlarga va boshqa tizim
xabarlariga (masalan, xabar qadalgani) tegmaydi.
"""

import asyncio
import logging
import time

from aiogram import types
from aiogram.utils.exceptions import (MessageToDeleteNotFound, NetworkError, RetryAfter,
                                      TelegramAPIError)

from loader import bot
from utils import site_api

#: O'chiriladigan xabar turlari — boshqa hech narsa
JOIN_LEFT_TYPES = (types.ContentType.NEW_CHAT_MEMBERS, types.ContentType.LEFT_CHAT_MEMBER)

GROUP_TYPES = (types.ChatType.GROUP, types.ChatType.SUPERGROUP)

#: Belgilangan guruhlar ro'yxati shuncha soniya eslab qolinadi
REFRESH_EVERY = 60

#: Bot saytdan oldin ishga tushsa, ro'yxatni shuncha marta so'rab ko'radi
LOAD_ATTEMPTS = 24
LOAD_PAUSE = 5

#: Tarmoq uzilsa bitta xabarni o'chirishga shuncha marta urinamiz
DELETE_ATTEMPTS = 5
NETWORK_PAUSE = 2

#: Yuzlab odam birdan qo'shilsa ham bir vaqtda shunchasi o'chiriladi, qolgani
#: navbat kutadi — Telegram «sekinroq» desa hammasi birdan qayta urinmasin
DELETE_AT_ONCE = 5

logger = logging.getLogger(__name__)


class CleanedChats:
    """Tozalash yoqilgan guruhlar. Sayt uzilib qolsa oxirgi ma'lum ro'yxat ishlaydi."""

    def __init__(self):
        self._ids = None
        self._expires = 0.0
        self._version = 0
        self._lock = asyncio.Lock()

    def reset(self):
        """Sozlama o'zgardi — keyingi xabarda ro'yxat saytdan qayta olinadi."""
        self._expires = 0.0
        self._version += 1

    async def has(self, chat_id) -> bool:
        async with self._lock:
            if time.monotonic() >= self._expires:
                await self._load()
        return chat_id in (self._ids or ())

    async def _load(self):
        version = self._version
        attempts = LOAD_ATTEMPTS if self._ids is None else 1
        for attempt in range(attempts):
            if attempt:
                await asyncio.sleep(LOAD_PAUSE)
            ids = await site_api.get_cleaned_chat_ids()
            if ids is not None:
                self._ids = ids
                break
        else:
            logger.warning("Tozalanadigan guruhlar ro'yxatini saytdan olib bo'lmadi")
        # So'rov ketayotganda sozlama o'zgargan bo'lsa — bu javob eskirgan, eslab qolinmaydi
        if version == self._version:
            self._expires = time.monotonic() + REFRESH_EVERY


cleaned_chats = CleanedChats()
delete_slots = asyncio.Semaphore(DELETE_AT_ONCE)


def is_join_or_left(message: types.Message) -> bool:
    return message.chat.type in GROUP_TYPES and message.content_type in JOIN_LEFT_TYPES


async def clean(message: types.Message):
    """Xabar «qo'shildi / chiqib ketdi» bo'lsa va guruh belgilangan bo'lsa — o'chiradi."""
    if not is_join_or_left(message) or not await cleaned_chats.has(message.chat.id):
        return

    async with delete_slots:
        await delete(message)


async def delete(message: types.Message):
    failures = 0
    while failures < DELETE_ATTEMPTS:
        try:
            await bot.delete_message(message.chat.id, message.message_id)
            return
        except MessageToDeleteNotFound:
            return                          # boshqa admin yoki bot o'chirib bo'lgan
        except RetryAfter as error:
            await asyncio.sleep(error.timeout)      # bu xato emas — Telegram «kut» dedi
        except (NetworkError, asyncio.TimeoutError):
            failures += 1
            await asyncio.sleep(NETWORK_PAUSE)
        except TelegramAPIError as error:
            logger.warning("Guruh xabarini o'chirib bo'lmadi (%s): %s", message.chat.id, error)
            return

    logger.warning("Guruh xabari %s urinishda ham o'chmadi (%s)", DELETE_ATTEMPTS,
                   message.chat.id)

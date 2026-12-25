"""Guruhdagi «qo'shildi / chiqib ketdi» xabarlarini tozalash.

Haqiqiy dispetcher va middleware'lar ishlaydi, faqat Telegram va sayt soxta.
Ishga tushirish: python -m unittest discover -s tests -t .
"""

import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ['BOT_TOKEN'] = '123456:TEST'
os.environ['ADMINS'] = '111'

from aiogram import Bot, Dispatcher, types                      # noqa: E402
from aiogram.utils.exceptions import (MessageCantBeDeleted, NetworkError,  # noqa: E402
                                      RetryAfter)

import filters, handlers, middlewares                           # noqa: E402,E401,F401
from loader import bot, dp                                      # noqa: E402
from utils import cleaner                                       # noqa: E402

MARKED, UNMARKED, CHANNEL = -1001, -1002, -1003
ADMIN, STRANGER = 111, 222
PERSON = {'id': 500, 'is_bot': False, 'first_name': "Sarvinoz"}


def message(chat_id=MARKED, message_id=77, chat_type='supergroup', **content):
    return {'update_id': message_id, 'message': {
        'message_id': message_id, 'date': 1, 'from': PERSON,
        'chat': {'id': chat_id, 'type': chat_type, 'title': "Guruh"}, **content}}


def press(data, user_id=ADMIN):
    return {'update_id': 1, 'callback_query': {
        'id': '9', 'chat_instance': '1', 'data': data,
        'from': {'id': user_id, 'is_bot': False, 'first_name': "Admin"},
        'message': {'message_id': 5, 'date': 1, 'text': 'x',
                    'chat': {'id': user_id, 'type': 'private', 'first_name': "Admin"}}}}


class CleanerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        Bot.set_current(bot)
        Dispatcher.set_current(dp)

        self.site_up = True
        self.rows = [
            {'id': 1, 'chat_id': MARKED, 'title': "Belgilangan", 'clean_service': True,
             'is_active': True, 'joined': 3},
            {'id': 2, 'chat_id': UNMARKED, 'title': "Belgilanmagan", 'clean_service': False,
             'is_active': True, 'joined': 0},
            {'id': 3, 'chat_id': CHANNEL, 'title': "Kanal", 'clean_service': False,
             'is_active': True, 'joined': 0},
        ]
        self.saved = []
        self.telegram = []            # Telegram'ga ketgan hamma so'rov
        self.gone = []                # haqiqatan o'chgan xabarlar
        self.delete_errors = []       # deleteMessage shu xatolarni navbat bilan qaytaradi
        self.can_delete = True

        self.sleep = AsyncMock()
        cleaner.cleaned_chats.__init__()
        cleaner.delete_slots = asyncio.Semaphore(cleaner.DELETE_AT_ONCE)
        for item in (patch.object(bot, 'request', self.fake_telegram),
                     patch('utils.site_api._request', self.fake_site),
                     patch('utils.cleaner.asyncio.sleep', self.sleep)):
            item.start()
            self.addCleanup(item.stop)

    async def fake_site(self, method, path, *, params=None, json=None):
        if not self.site_up:
            return False, {'error': 'tarmoq'}
        if path.endswith('/admin/'):
            return True, {'ok': True, 'is_admin': False}
        if method == 'GET':
            return True, {'ok': True, 'results': [dict(row) for row in self.rows]}
        row_id = int(path.rstrip('/').rsplit('/', 1)[-1])
        self.saved.append((row_id, json))
        for row in self.rows:
            if row['id'] == row_id:
                row.update(json)
        return True, {'ok': True}

    async def fake_telegram(self, method, data=None, files=None, **kwargs):
        self.telegram.append((method, data or {}))
        if method == 'deleteMessage' and self.delete_errors:
            raise self.delete_errors.pop(0)
        if method == 'deleteMessage':
            self.gone.append(data['message_id'])
        if method == 'getChat':
            kind = 'channel' if data['chat_id'] == CHANNEL else 'supergroup'
            return {'id': data['chat_id'], 'type': kind, 'title': "Guruh"}
        if method == 'getChatMember':
            return {'status': 'administrator', 'can_delete_messages': self.can_delete,
                    'user': {'id': bot.id, 'is_bot': True, 'first_name': "Bot"}}
        if method == 'editMessageText':
            return {'message_id': 5, 'date': 1, 'chat': {'id': ADMIN, 'type': 'private'}}
        return True

    async def feed(self, update):
        self.telegram.clear()
        await dp.process_update(types.Update(**update))
        return list(self.telegram)

    def deleted(self):
        return [(data['chat_id'], data['message_id'])
                for method, data in self.telegram if method == 'deleteMessage']

    # ---------------- O'chirish ----------------

    async def test_deletes_joined_and_left_messages(self):
        await self.feed(message(new_chat_members=[PERSON], message_id=10))
        self.assertEqual(self.deleted(), [(MARKED, 10)])
        await self.feed(message(left_chat_member=PERSON, message_id=11))
        self.assertEqual(self.deleted(), [(MARKED, 11)])

    async def test_leaves_every_other_message_alone(self):
        others = [
            {'text': "Salom"},
            {'text': "/start"},
            {'photo': [{'file_id': 'a', 'file_unique_id': 'b', 'width': 1, 'height': 1}]},
            {'new_chat_title': "Yangi nom"},
            {'pinned_message': message(text="Qadalgan")['message']},
        ]
        for content in others:
            with self.subTest(content=next(iter(content))):
                self.assertEqual(await self.feed(message(**content)), [])

    async def test_does_nothing_in_groups_that_are_not_marked(self):
        for chat_id in (UNMARKED, -1999):
            self.assertEqual(await self.feed(message(chat_id, new_chat_members=[PERSON])), [])

    async def test_waits_and_retries_when_telegram_asks_to_slow_down(self):
        self.delete_errors = [RetryAfter(7), NetworkError('uzildi'), asyncio.TimeoutError()]
        await self.feed(message(new_chat_members=[PERSON]))
        self.assertEqual(len(self.deleted()), 4)
        self.assertEqual(self.sleep.await_args_list[0].args, (7,))

    async def test_big_wave_of_joins_is_cleaned_completely(self):
        self.delete_errors = [RetryAfter(3) for _ in range(12)]
        await asyncio.gather(*(
            dp.process_update(types.Update(**message(new_chat_members=[PERSON], message_id=number)))
            for number in range(1, 301)))
        self.assertEqual(sorted(self.gone), list(range(1, 301)))

    async def test_stops_trying_when_network_stays_down(self):
        self.delete_errors = [NetworkError('uzildi') for _ in range(50)]
        with self.assertLogs('utils.cleaner', 'WARNING'):
            await self.feed(message(new_chat_members=[PERSON]))
        self.assertEqual(len(self.deleted()), cleaner.DELETE_ATTEMPTS)

    async def test_change_made_during_refresh_is_not_lost(self):
        chats = cleaner.cleaned_chats

        async def switched_off_meanwhile():
            chats.reset()                      # javob yo'lda ekan admin to'xtatdi
            return {MARKED}
        with patch('utils.site_api.get_cleaned_chat_ids', switched_off_meanwhile):
            await chats.has(MARKED)

        self.rows[0]['clean_service'] = False
        await self.feed(message(new_chat_members=[PERSON]))
        self.assertEqual(self.deleted(), [])

    async def test_gives_up_quietly_when_bot_has_no_right(self):
        self.delete_errors = [MessageCantBeDeleted("Message can't be deleted")]
        with self.assertLogs('utils.cleaner', 'WARNING'):
            sent = await self.feed(message(new_chat_members=[PERSON]))
        self.assertEqual([method for method, _ in sent], ['deleteMessage'])

    async def test_waits_for_site_when_bot_starts_first(self):
        self.site_up = False

        async def site_comes_up(_seconds):
            self.site_up = True
        self.sleep.side_effect = site_comes_up

        await self.feed(message(new_chat_members=[PERSON]))
        self.assertEqual(len(self.deleted()), 1)

    async def test_keeps_last_known_groups_when_site_goes_down(self):
        await self.feed(message(new_chat_members=[PERSON]))
        self.site_up = False
        cleaner.cleaned_chats.reset()
        with self.assertLogs('utils.cleaner', 'WARNING'):
            await self.feed(message(new_chat_members=[PERSON]))
        self.assertEqual(len(self.deleted()), 1)

    # ---------------- Admin menyusi ----------------

    def alert(self):
        return next(data.get('text') for method, data in self.telegram
                    if method == 'answerCallbackQuery')

    async def test_admin_turns_cleaning_on_and_it_works_at_once(self):
        await self.feed(message(UNMARKED, new_chat_members=[PERSON]))
        self.assertEqual(self.deleted(), [])

        await self.feed(press('admin:clean_set:2:1'))
        self.assertEqual(self.saved, [(2, {'clean_service': True})])
        await self.feed(message(UNMARKED, new_chat_members=[PERSON], message_id=30))
        self.assertEqual(self.deleted(), [(UNMARKED, 30)])

        await self.feed(press('admin:clean_set:2:0'))
        await self.feed(message(UNMARKED, new_chat_members=[PERSON]))
        self.assertEqual(self.deleted(), [])

    async def test_menu_shows_which_groups_are_marked(self):
        sent = await self.feed(press('admin:clean'))
        markup = next(data['reply_markup'] for method, data in sent
                      if method == 'editMessageText')
        self.assertIn('admin:clean_set:1:0', markup)
        self.assertIn('admin:clean_set:2:1', markup)

    async def test_explains_missing_right_and_channel_instead_of_saving(self):
        self.can_delete = False
        await self.feed(press('admin:clean_set:2:1'))
        self.assertIn("huquqi yo'q", self.alert())
        await self.feed(press('admin:clean_set:3:1'))
        self.assertIn("Bu kanal", self.alert())
        self.assertLessEqual(len(self.alert()), 200)
        self.assertEqual(self.saved, [])

    async def test_stranger_cannot_change_anything(self):
        for data in ('admin:clean', 'admin:clean_set:2:1'):
            sent = await self.feed(press(data, user_id=STRANGER))
            self.assertEqual([method for method, _ in sent], ['answerCallbackQuery'])
        self.assertEqual(self.saved, [])


if __name__ == '__main__':
    unittest.main()

"""Eski «qo'shildi / chiqib ketdi» xabarlarini tozalash skripti — soxta guruhda."""

import io
import sys
import types
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

try:
    import telethon                                             # noqa: F401
except ImportError:
    # Kutubxona faqat tozalash paytida o'rnatiladi — testga nomlarining o'zi yetadi
    for name in ('telethon', 'telethon.errors', 'telethon.sessions'):
        sys.modules[name] = types.ModuleType(name)
    sys.modules['telethon'].TelegramClient = object
    errors = sys.modules['telethon.errors']
    errors.RPCError = type('RPCError', (Exception,), {})
    errors.MessageDeleteForbiddenError = type('MessageDeleteForbiddenError', (errors.RPCError,), {})
    sys.modules['telethon.sessions'].StringSession = object

from tools import clean_old_joins as tool                       # noqa: E402

NOW = datetime(2026, 12, 25, 16, 0, tzinfo=timezone.utc)
OLD, FRESH = NOW - timedelta(days=30), NOW - timedelta(hours=3)


def service(action):
    return type(action, (), {})()


class FakeGroup:
    """Telegram o'rnida: xabarlar, o'chirish va 48 soat cheklovi."""

    def __init__(self, messages, refuse_old=False, stuck=(), ignore=False):
        self.messages = messages
        self.refuse_old = refuse_old
        self.stuck = set(stuck)            # hech qachon o'chmaydigan xabarlar
        self.ignore = ignore               # xatosiz javob beradi, lekin o'chirmaydi
        self.calls = []
        self.reads = 0

    async def get_messages(self, chat, ids):
        assert len(ids) <= 100
        self.reads += 1
        return [self.messages.get(number) for number in ids]

    async def delete_messages(self, chat, ids):
        assert len(ids) <= 100
        self.calls.append(list(ids))
        if self.stuck & set(ids) or self.refuse_old and any(
                self.messages[number].date == OLD for number in ids):
            raise tool.MessageDeleteForbiddenError("MESSAGE_DELETE_FORBIDDEN")
        if self.ignore:
            return
        for number in ids:
            self.messages.pop(number, None)


def group(**kwargs):
    kinds = ['MessageActionChatJoinedByLink', 'MessageActionChatAddUser',
             'MessageActionChatJoinedByRequest', 'MessageActionChatDeleteUser',
             None, 'MessageActionPinMessage', 'MessageActionChatEditTitle',
             'MessageActionChannelCreate']
    messages = {}
    for number in range(1, 801):
        kind = kinds[number % len(kinds)]
        # 301–700 oralig'i butunlay o'chirilgan: katta bo'shliq skriptni to'xtatib qo'ymasin
        if 300 < number <= 700:
            continue
        messages[number] = types.SimpleNamespace(
            id=number, date=OLD if number <= 300 else FRESH,
            action=service(kind) if kind else None)
    return FakeGroup(messages, **kwargs)


class CleanOldJoinsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        sleep = patch.object(tool.asyncio, 'sleep', AsyncMock())
        sleep.start()
        self.addCleanup(sleep.stop)

    async def run_with(self, fake, *answers, days=None):
        screen = io.StringIO()
        with patch('builtins.input', side_effect=list(answers)) as asked, redirect_stdout(screen):
            await tool.clean(fake, 'chat', now=NOW, days=days)
        self.screen = screen.getvalue()
        self.assertEqual(asked.call_count, len(answers))
        return fake

    @staticmethod
    def split(fake):
        joins = [n for n, m in fake.messages.items() if tool.kind_of(m)]
        return joins, len(fake.messages) - len(joins)

    async def test_removes_every_join_and_left_and_nothing_else(self):
        fake = group()
        joins, others = self.split(fake)
        self.assertEqual((len(joins), others), (200, 200))
        await self.run_with(fake, 'ha', '199')
        self.assertEqual(self.split(fake), ([], 200))
        self.assertIn("200 ta xabar o'chdi, 0 tasi guruhda qoldi", self.screen)
        self.assertEqual(fake.calls[0], [min(joins)])          # avval faqat bittasi

    async def test_only_ha_means_yes(self):
        for answer in ('', "yo'q", 'yes', 'h'):
            fake = await self.run_with(group(), answer)
            self.assertEqual(fake.calls, [])

    async def test_repeated_ha_does_not_confirm_the_second_step(self):
        for answer in ('ha', '', '200'):
            fake = await self.run_with(group(), 'ha', answer)
            self.assertEqual([len(ids) for ids in fake.calls], [1])

    async def test_offers_only_fresh_ones_when_old_are_refused(self):
        fake = await self.run_with(group(refuse_old=True), 'ha', '49')
        joins, others = self.split(fake)
        self.assertTrue(joins and all(fake.messages[n].date == OLD for n in joins))
        self.assertEqual((len(joins), others), (151, 200))
        self.assertIn("49 ta xabar o'chdi, 151 tasi guruhda qoldi", self.screen)

    async def test_one_stuck_message_does_not_stop_the_others(self):
        fake = await self.run_with(group(stuck=[242]), 'ha', '199')
        self.assertEqual(self.split(fake), ([242], 200))
        self.assertIn("199 ta xabar o'chdi, 1 tasi guruhda qoldi", self.screen)

    async def test_does_not_claim_success_when_nothing_really_disappears(self):
        fake = await self.run_with(group(ignore=True), 'ha', "")
        self.assertIn("Eski xabar o'chmadi", self.screen)
        self.assertEqual(self.split(fake), (self.split(group())[0], 200))

    async def test_warns_when_the_end_of_the_group_may_not_be_reached(self):
        fake = group()
        await self.run_with(fake, '')
        self.assertNotIn("Diqqat", self.screen)
        fake.messages = {n: m for n, m in fake.messages.items() if n <= 300}
        await self.run_with(fake, '')
        self.assertIn("Diqqat", self.screen)

    async def test_last_days_only_touches_that_period_and_is_quick(self):
        # Har 10 daqiqada bitta xabar, 20 000 ta: 7 kun = oxirgi 1008 ta
        def big():
            return FakeGroup({n: types.SimpleNamespace(
                id=n, date=NOW - timedelta(minutes=10 * (20_000 - n)),
                action=service('MessageActionChatJoinedByLink') if n % 2 else None)
                for n in range(1, 20_001)})
        since = NOW - timedelta(days=7)
        wanted = {n for n, m in big().messages.items() if m.action and m.date >= since}

        fake = await self.run_with(big(), 'ha', str(len(wanted) - 1), days=7)
        self.assertEqual(set(big().messages) - set(fake.messages), wanted)

        counted = await self.run_with(big(), '', days=7)
        self.assertLess(counted.reads, 60)                      # butun guruh — 200 dan ko'p
        self.assertNotIn("Diqqat", self.screen)

    async def test_keys_pressed_while_waiting_do_not_answer_the_question(self):
        order, termios, stdin = [], MagicMock(), MagicMock()
        termios.tcflush.side_effect = lambda *args: order.append('tozalandi')
        stdin.isatty.return_value = True
        with patch.dict(sys.modules, termios=termios), patch.object(tool.sys, 'stdin', stdin), \
                patch('builtins.input', side_effect=lambda text: order.append('savol') or 'ha'):
            self.assertTrue(tool.confirmed("Savol?", 'ha'))
        self.assertEqual(order, ['tozalandi', 'savol'])

    async def test_says_nothing_to_clean_in_a_clean_group(self):
        fake = group()
        fake.messages = {n: m for n, m in fake.messages.items() if not tool.kind_of(m)}
        await self.run_with(fake)
        self.assertEqual(fake.calls, [])


if __name__ == '__main__':
    unittest.main()

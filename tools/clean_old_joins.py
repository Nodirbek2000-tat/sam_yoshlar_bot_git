"""Guruhdagi ESKI «qo'shildi / chiqib ketdi» xabarlarini bir marta tozalash.

Yangilarini bot o'zi o'chiradi (`utils/cleaner.py`), lekin oddiy Bot API eski
xabarlarni ko'rsatmaydi. Shuning uchun bu skript bot tokeni bilan Telegram'ga
MTProto (Telethon) orqali ulanadi va xabarlarni raqami bo'yicha ochib ko'radi.
Hech kimning shaxsiy hisobiga kirmaydi.

Tartibi: avval faqat sanaydi → eng eskisidan bittasida sinaydi → tasdiqlansa
qolganini o'chiradi. Odamlar yozgan va boshqa xabarlarga tegmaydi.

Telethon botga doimiy kerak emas, faqat shu ishga vaqtincha o'rnatiladi:

    docker exec -it samyosh_bot sh -c "pip install -q --target /tmp/telethon \
        telethon==1.46.0 && PYTHONPATH=/tmp/telethon python -m tools.clean_old_joins @guruh 7"

Oxiridagi 7 — faqat oxirgi 7 kun. Yozilmasa butun guruh ko'riladi (ancha uzoq).
"""

import asyncio
import sys
from collections import Counter, namedtuple
from datetime import datetime, timedelta, timezone
from getpass import getpass

from telethon import TelegramClient
from telethon.errors import MessageDeleteForbiddenError, RPCError
from telethon.sessions import StringSession

#: O'chiriladigan xabar turlari — ro'yxatda yo'q hech narsa o'chirilmaydi
JOINED, LEFT = "qo'shildi", "chiqib ketdi"
KINDS = {
    'MessageActionChatAddUser': JOINED,
    'MessageActionChatJoinedByLink': JOINED,
    'MessageActionChatJoinedByRequest': JOINED,
    'MessageActionChatJoinedViaCommunity': JOINED,
    'MessageActionChatDeleteUser': LEFT,
}

#: Oddiy guruh kattalashtirilganda (superguruh) yangi tarix shu xabardan boshlanadi
MIGRATED = 'MessageActionChannelMigrateFrom'

#: Telegram bitta so'rovda shuncha xabarni ko'rsatadi va o'chiradi
CHUNK = 100

#: Ketma-ket shuncha bo'lak bo'sh chiqsa — guruhning oxiriga yetilgan
EMPTY_CHUNKS = 50

#: Oxirgi ko'rilgan xabar bir kundan yangi bo'lsa oxiri yaqin — kamroq tekshirish yetadi
EMPTY_CHUNKS_RECENT = 10
RECENT = timedelta(days=1)

#: Oxirgi kunlar qayerdan boshlanishi shunday katta qadam bilan topiladi
STRIDE = CHUNK * 10

#: So'rovlar orasidagi tanaffus (soniya)
PAUSE = 0.5

#: Telegram «kut» desa, shu soniyagacha o'zi kutadi
FLOOD_WAIT = 300

#: 48 soatdan eski xabarni o'chirishga Telegram botga ruxsat bermasligi mumkin
#: (bir soat — savollarga javob berilguncha o'tadigan vaqt uchun zaxira)
FRESH = timedelta(hours=47)

Found = namedtuple('Found', 'id kind date')
Scan = namedtuple('Scan', 'found others newest migrated')


def kind_of(message):
    """«qo'shildi», «chiqib ketdi» yoki `None` — boshqa har qanday xabar."""
    return KINDS.get(type(getattr(message, 'action', None)).__name__)


def chunks(items):
    for start in range(0, len(items), CHUNK):
        yield items[start:start + CHUNK]


async def existing_messages(client, chat, start):
    messages = await client.get_messages(chat, ids=list(range(start, start + CHUNK)))
    await asyncio.sleep(PAUSE)
    return [message for message in messages if message is not None]


async def start_of(client, chat, since):
    """Sanashni qayerdan boshlash: shu raqamdan oldingi hamma xabar `since` dan eski."""
    start = probe = 1
    empty = 0
    while empty < EMPTY_CHUNKS * CHUNK // STRIDE:
        existing = await existing_messages(client, chat, probe)
        if existing and existing[-1].date >= since:
            break
        if existing:
            start = probe
        empty = 0 if existing else empty + 1
        probe += STRIDE
    return start


async def scan(client, chat, now, since=None):
    """Guruhni (yoki `since` dan keyingi qismini) ko'radi, hech narsani o'zgartirmaydi."""
    found, others, newest, migrated, empty = [], 0, None, False, 0
    start = await start_of(client, chat, since) if since else 1

    while empty < (EMPTY_CHUNKS_RECENT if newest and newest >= now - RECENT else EMPTY_CHUNKS):
        existing = await existing_messages(client, chat, start)
        empty = 0 if existing else empty + 1

        for message in existing:
            newest = message.date
            if since and message.date < since:
                continue
            kind = kind_of(message)
            if kind:
                found.append(Found(message.id, kind, message.date))
            else:
                others += 1
                migrated = migrated or type(message.action).__name__ == MIGRATED

        start += CHUNK
        print(f"\rKo'rilyapti: {start - 1}-xabargacha, topildi: {len(found)} ", end='', flush=True)

    print()
    return Scan(found, others, newest, migrated)


async def remaining(client, chat, ids):
    """Shu xabarlardan hali o'chmaganlari — Telegram'ning o'zidan qayta so'raladi."""
    left = []
    for part in chunks(ids):
        messages = await client.get_messages(chat, ids=part)
        left += [message.id for message in messages if message is not None]
        await asyncio.sleep(PAUSE)
    return left


async def delete_part(client, chat, ids) -> int:
    """Nechta xabar qabul qilindi. Bittasi o'chmaydigan bo'lsa butun bo'lak rad etiladi —
    shunda ikkiga bo'lib urinamiz, qolganlari o'chaveradi."""
    try:
        await client.delete_messages(chat, ids)
        return len(ids)
    except MessageDeleteForbiddenError:
        if len(ids) == 1:
            return 0
    finally:
        await asyncio.sleep(PAUSE)

    middle = len(ids) // 2
    return (await delete_part(client, chat, ids[:middle])
            + await delete_part(client, chat, ids[middle:]))


async def remove(client, chat, ids):
    """O'chiradi va haqiqatan o'chmay qolganlarini qaytaradi."""
    for number, part in enumerate(chunks(ids), start=1):
        accepted = await delete_part(client, chat, part)
        print(f"\rO'chirilyapti: {min(number * CHUNK, len(ids))}/{len(ids)} ", end='', flush=True)
        if not accepted:
            break                           # butun bo'lak rad etildi — davom etish befoyda
    print()
    return await remaining(client, chat, ids)


def forget_typed_keys():
    """Kutish paytida bosilgan tugmalar keyingi savolga javob bo'lib tushmasin."""
    try:
        import termios                      # faqat Linux'da (serverda) bor
    except ImportError:
        return
    if sys.stdin.isatty():
        termios.tcflush(sys.stdin, termios.TCIFLUSH)


def confirmed(question, answer):
    """Faqat aynan `answer` yozilsa — rozilik. Enter yoki boshqa narsa — yo'q."""
    forget_typed_keys()
    return input(f"{question}\n  Rozi bo'lsangiz «{answer}» deb yozing, "
                 "to'xtatish — Enter: ").strip().lower() == answer


async def clean(client, chat, now=None, days=None):
    """Butun suhbat: sanash → bittada sinash → tasdiqlansa o'chirish."""
    now = now or datetime.now(timezone.utc)
    result = await scan(client, chat, now, now - timedelta(days=days) if days else None)
    found = sorted(result.found, key=lambda item: item.id)

    if result.newest:
        print(f"Guruhda ko'rilgan oxirgi xabar: {result.newest:%d.%m.%Y}")
    if not result.newest or result.newest < now - FRESH:
        print("Diqqat: guruhda bundan yangi xabar bo'lsa, oxirigacha ko'rilmagan.")
    if days:
        print(f"Faqat oxirgi {days} kun ko'rildi, undan eskisiga tegilmaydi.")
    if result.migrated:
        print("Guruh kattalashtirilgunga qadar yozilgan xabarlar bu yerdan ko'rinmaydi.")
    if not found:
        print("Kirdi-chiqdi xabari topilmadi.")
        return

    fresh = [item for item in found if item.date >= now - FRESH]
    counts = Counter(item.kind for item in found)
    print(f"Topildi: {len(found)} ta. «{JOINED}» — {counts[JOINED]}, «{LEFT}» — {counts[LEFT]}. "
          f"2 kundan eskisi: {len(found) - len(fresh)}")
    print(f"Boshqa {result.others} ta xabarga tegilmaydi.\n")

    oldest, rest = found[0], found[1:]
    if not confirmed(f"1-qadam. Sinov: eng eskisidan ({oldest.date:%d.%m.%Y}) "
                     "faqat BITTASI o'chiriladi.", 'ha'):
        print("Hech narsa o'chirilmadi.")
        return

    if not await remove(client, chat, [oldest.id]):
        print("Sinov o'tdi: xabar o'chdi.\n")
    elif oldest in fresh:
        print("Xabar o'chmadi: Telegram ruxsat bermadi. To'xtatildi.")
        return
    else:
        print("Eski xabar o'chmadi: Telegram botga 2 kundan eskisini o'chirtirmadi.\n")
        rest = fresh

    # Ikkinchi rozilik — xabarlar soni: adashib takror yozilgan «ha» o'tib ketmaydi
    if rest and not confirmed(f"2-qadam. Yana {len(rest)} ta xabar o'chiriladi. "
                              "Qaytarib bo'lmaydi.", str(len(rest))):
        print("To'xtatildi, qolganiga tegilmadi.")
        return

    if rest:
        await remove(client, chat, [item.id for item in rest])
    left = await remaining(client, chat, [item.id for item in found])
    print(f"Tugadi: {len(found) - len(left)} ta xabar o'chdi, {len(left)} tasi guruhda qoldi.")


async def main():
    from data import config

    group, *rest = sys.argv[1:] or ['']
    if not group or len(rest) > 1 or rest and not (rest[0].isdigit() and int(rest[0])):
        raise SystemExit("Guruhni va kunlar sonini yozing: "
                         "python -m tools.clean_old_joins @guruh 7")
    days = int(rest[0]) if rest else None

    # Kalitlar hech qayerga saqlanmaydi: sessiya ham faqat xotirada turadi
    api_id = input("api_id: ").strip()
    if not api_id.isdigit():
        raise SystemExit("api_id faqat raqamlardan iborat bo'ladi.")
    api_hash = getpass("api_hash (joylab, Enter bosing — ekranda ko'rinmaydi): ").strip()

    client = TelegramClient(StringSession(), int(api_id), api_hash,
                            receive_updates=False, flood_sleep_threshold=FLOOD_WAIT,
                            raise_last_call_error=True)
    await client.start(bot_token=config.BOT_TOKEN)
    try:
        chat = await client.get_entity(group)
        rights = await client.get_permissions(chat, 'me')
        if not (rights.is_admin and rights.delete_messages):
            raise SystemExit("Botda bu guruhda «Delete messages» huquqi yo'q.")
        print(f"\nGuruh: {chat.title}\nAvval faqat sanaymiz, hech narsa o'chirilmaydi.")
        await clean(client, chat, days=days)
    finally:
        await client.disconnect()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nTo'xtatildi.")
    except (RPCError, OSError, ValueError) as error:
        raise SystemExit(f"\nTo'xtab qoldi: {error}\n"
                         "Qayta ishga tushirsangiz, qolganidan davom etadi.")

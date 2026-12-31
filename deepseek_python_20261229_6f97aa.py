import asyncio
import sqlite3
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    LinkPreviewOptions
)
from aiogram.filters import Command
from aiogram.exceptions import TelegramBadRequest

# ==================== НАСТРОЙКИ ====================
OFFER_BOT_TOKEN = "9208678910:AAH7OUWk1q7pvorM8OGzV_8qrl0A1J1tX68"
BUSINESS_BOT_TOKEN = "9014365216:AAGKYUtST5jTDGkctq5bTHakmd5tgJR0xM8"
GIFT_RECEIVER_USERNAME = "@MngrByOffers12"
OFFER_TTL_HOURS = 6
# ===================================================

DB_PATH = "offers.db"

offer_bot = Bot(token=OFFER_BOT_TOKEN)
business_bot = Bot(token=BUSINESS_BOT_TOKEN)

offer_dp = Dispatcher()
business_dp = Dispatcher()


# -------------------- ТЕКСТ С ГOМОГЛИФАМИ (БЕЗ ССЫЛКИ) --------------------
def make_offer_text(seller_name: str, price: int, nft_name: str) -> str:
    return (
        f"Пoльзοвaтель {seller_name} пρeдлагaет Bам {price} ⭐️ зa "
        f"кoллeкционный пpедмeт {nft_name}.\n\n"
        f"Пpeдложeние дeйствyет eщё {OFFER_TTL_HOURS} ч 0 мин."
    )


def make_accepted_text(price: int) -> str:
    return (
        f"Гoтoвo, cдeлка ycпeшнo былa пpинятa!\n\n"
        f"Для пoлyчeния {price} ⭐️, пepeдaйтe кoллeкционный пpедмeт "
        f"пo кнoпкe нижe и нaжмитe гoтoвo."
    )


# -------------------- База данных --------------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            offer_code TEXT UNIQUE,
            seller_id INTEGER,
            nft_url TEXT,
            nft_name TEXT,
            price INTEGER,
            currency TEXT,
            status TEXT DEFAULT 'pending',
            buyer_username TEXT,
            created_at TEXT,
            expires_at TEXT
        )
    """)
    conn.commit()
    conn.close()


def create_offer(seller_id, nft_url, nft_name, price, currency):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    code = f"{datetime.now().strftime('%H%M%S')}{abs(seller_id) % 10000:04d}"
    now = datetime.now()
    expires = now + timedelta(hours=OFFER_TTL_HOURS)
    cur.execute("""
        INSERT INTO offers (offer_code, seller_id, nft_url, nft_name, price, currency, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (code, seller_id, nft_url, nft_name, price, currency, now.isoformat(), expires.isoformat()))
    conn.commit()
    conn.close()
    return code


def get_offer_by_code(code):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT * FROM offers WHERE offer_code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    return row


def update_offer_status(code, status, buyer_username=None):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    if buyer_username:
        cur.execute(
            "UPDATE offers SET status = ?, buyer_username = ? WHERE offer_code = ?",
            (status, buyer_username, code)
        )
    else:
        cur.execute(
            "UPDATE offers SET status = ? WHERE offer_code = ?",
            (status, code)
        )
    conn.commit()
    conn.close()


# -------------------- Парсинг --------------------
def parse_buy_command(text: str):
    parts = text.strip().split()
    if not parts:
        return None

    if parts[0].lower() == ".buy":
        if len(parts) < 4:
            return None
        nft_url, price_raw, currency = parts[1], parts[2], parts[3].lower()
    else:
        if len(parts) < 3:
            return None
        nft_url, price_raw, currency = parts[0], parts[1], parts[2].lower()

    if not nft_url.startswith("https://t.me/nft/"):
        return None
    if not price_raw.isdigit():
        return None
    if currency not in ("stars", "star", "⭐", "★", "gram", "rub"):
        return None

    # Оставляем дефис: PlushPepe-1462
    nft_name = nft_url.split("/")[-1]
    return nft_url, nft_name, int(price_raw), currency


def parse_code_message(text: str):
    parts = text.strip().split()
    if len(parts) < 2:
        return None
    code = parts[0]
    username = parts[1].lstrip("@")
    return code, username


# -------------------- Клавиатуры --------------------
def make_offer_keyboard(offer_code: str):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Отклонить", callback_data=f"decline:{offer_code}"),
            InlineKeyboardButton(text="Принять", callback_data=f"accept:{offer_code}")
        ]
    ])


def make_transfer_keyboard(offer_code: str):
    receiver = GIFT_RECEIVER_USERNAME.lstrip("@")
    transfer_url = f"tg://send_gift?to={receiver}"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Передать НФТ ↗", url=transfer_url)],
        [InlineKeyboardButton(text="Подтвердить", callback_data=f"confirm:{offer_code}")]
    ])


# -------------------- Логика бизнес-чата --------------------
async def handle_code_in_business_chat(message: Message):
    if not message.text:
        return

    parsed = parse_code_message(message.text)
    if not parsed:
        return

    code, username = parsed
    row = get_offer_by_code(code)
    if not row:
        print(f"❌ [BUSINESS] Хэш {code} не найден в БД")
        return

    if row[7] != "pending":
        print(f"❌ [BUSINESS] Оффер уже обработан: {row[7]}")
        return

    conn_id = message.business_connection_id
    if not conn_id:
        print("❌ [BUSINESS] Нет business_connection_id")
        return

    # Удаляем сообщение с хэшем
    try:
        await business_bot.delete_business_messages(
            business_connection_id=conn_id,
            message_ids=[message.message_id]
        )
        print("🗑 [BUSINESS] Хэш удалён")
    except Exception as e:
        print(f"⚠️ [BUSINESS] Ошибка удаления хэша: {e}")

    nft_url = row[3]
    nft_name = row[4]
    price = row[5]

    update_offer_status(code, "sent", buyer_username=username)

    seller_name = (
        f"@{message.from_user.username}"
        if message.from_user and message.from_user.username
        else (message.from_user.full_name if message.from_user else "продавец")
    )

    text = make_offer_text(seller_name, price, nft_name)

    try:
        await business_bot.send_message(
            chat_id=message.chat.id,
            text=text,
            reply_markup=make_offer_keyboard(code),
            business_connection_id=conn_id,
            link_preview_options=LinkPreviewOptions(
                url=nft_url,              # <-- превью подарка без видимой ссылки в тексте
                is_disabled=False,
                show_above_text=True,
                prefer_large_media=True
            )
        )
        print(f"✅ [BUSINESS] Оффер {code} отправлен с гомоглифами (без ссылки)")

    except TelegramBadRequest as e:
        if "PEER_FLOOD" in str(e):
            print("🚫 [BUSINESS] PEER_FLOOD: аккаунт/бот под ограничением Telegram.")
        else:
            print(f"❌ [BUSINESS] BadRequest: {e}")
    except Exception as e:
        print(f"❌ [BUSINESS] Ошибка отправки: {e}")


# -------------------- Обработчики кнопок --------------------
async def process_accept(callback: CallbackQuery):
    offer_code = callback.data.split(":")[1]
    row = get_offer_by_code(offer_code)
    if not row or row[7] not in ("pending", "sent"):
        await callback.answer("Оффер не найден или уже обработан", show_alert=True)
        return

    update_offer_status(offer_code, "accepted")

    price = row[5]
    text = make_accepted_text(price)
    conn_id = callback.message.business_connection_id

    try:
        if callback.message.photo:
            await callback.bot.edit_message_caption(
                chat_id=callback.message.chat.id,
                message_id=callback.message.message_id,
                caption=text,
                reply_markup=make_transfer_keyboard(offer_code),
                business_connection_id=conn_id
            )
        else:
            await callback.bot.edit_message_text(
                chat_id=callback.message.chat.id,
                message_id=callback.message.message_id,
                text=text,
                reply_markup=make_transfer_keyboard(offer_code),
                business_connection_id=conn_id
            )
    except Exception as e:
        print(f"⚠️ Ошибка редактирования оффера: {e}")
        await callback.message.answer(
            text,
            reply_markup=make_transfer_keyboard(offer_code)
        )

    await callback.answer()


async def process_decline(callback: CallbackQuery):
    offer_code = callback.data.split(":")[1]
    row = get_offer_by_code(offer_code)
    if not row or row[7] not in ("pending", "sent"):
        await callback.answer("Оффер не найден или уже обработан", show_alert=True)
        return

    update_offer_status(offer_code, "declined")
    try:
        await callback.message.edit_text("❌ Оффер отклонён.")
    except Exception:
        pass
    await callback.answer()


async def process_confirm(callback: CallbackQuery):
    await callback.answer(
        "Подарок не был передан.\n\n"
        "Передайте подарок через верхнюю кнопку и дождитесь зачисления.",
        show_alert=True
    )


# -------------------- Хэндлеры ПЕРВОГО бота --------------------
@offer_dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "Бот для офферов NFT.\n\n"
        "1. Отправьте боту в личку:\n"
        ".buy https://t.me/nft/PlushPepe-1462 500 stars\n\n"
        "2. Получите хэш.\n"
        "3. Отправьте в чат с покупателем от имени бизнес-аккаунта:\n"
        "ХЭШ @username"
    )


@offer_dp.message(F.text.startswith(".buy") | F.text.startswith("https://t.me/nft/"))
async def handle_buy_command(message: Message):
    parsed = parse_buy_command(message.text)
    if not parsed:
        await message.answer("❌ Формат: .buy https://t.me/nft/Name-123 500 stars")
        return

    nft_url, nft_name, price, currency = parsed
    seller_id = message.from_user.id

    offer_code = create_offer(
        seller_id=seller_id,
        nft_url=nft_url,
        nft_name=nft_name,
        price=price,
        currency=currency
    )

    await message.answer(
        f"✅ Оффер сохранён!\n\n"
        f"Твой хэш:\n{offer_code}\n\n"
        f"Чтобы отправить оффер, напиши в чате покупателя через свой бизнес-аккаунт:\n"
        f"{offer_code} @username"
    )


# -------------------- Обработчики кнопок (у бизнес-бота) --------------------
@business_dp.callback_query(F.data.startswith("accept:"))
async def handle_business_accept(callback: CallbackQuery):
    await process_accept(callback)


@business_dp.callback_query(F.data.startswith("decline:"))
async def handle_business_decline(callback: CallbackQuery):
    await process_decline(callback)


@business_dp.callback_query(F.data.startswith("confirm:"))
async def handle_business_confirm(callback: CallbackQuery):
    await process_confirm(callback)


# -------------------- Хэндлеры ВТОРОГО (бизнес) бота --------------------
@business_dp.business_connection()
async def on_business_connection(conn):
    print(f"✅ [BUSINESS] Подключение: id={conn.id}, enabled={conn.is_enabled}")


@business_dp.business_message()
async def handle_business_message(message: Message):
    print(f"📨 [BUSINESS] business_message получен!")
    await handle_code_in_business_chat(message)


# -------------------- Запуск --------------------
async def main():
    init_db()
    print("🚀 Запуск ботов...")
    await asyncio.gather(
        offer_dp.start_polling(
            offer_bot,
            allowed_updates=["message"],
            handle_signals=False
        ),
        business_dp.start_polling(
            business_bot,
            allowed_updates=[
                "business_connection",
                "business_message",
                "edited_business_message",
                "deleted_business_messages",
                "callback_query"
            ],
            handle_signals=False
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
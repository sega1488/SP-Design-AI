
import asyncio
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from dotenv import load_dotenv
from groq import AsyncGroq

load_dotenv()
logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
OWNER_ID = 5349090269
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
DB_PATH = os.getenv("DB_PATH", "sp_design_ai.sqlite3")

if not BOT_TOKEN or not GROQ_API_KEY:
    raise RuntimeError("Set BOT_TOKEN and GROQ_API_KEY in environment variables.")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
groq = AsyncGroq(api_key=GROQ_API_KEY)


# --------------------------------------------------
# УСЛУГИ
# --------------------------------------------------

SERVICES = {
    "photo": {
        "name": "📸 Фото Пак",
        "description": "Создание фотопаков и улучшение готовых фотографий.",
        "question": (
            "Расскажи, пожалуйста, что именно нужно сфотографировать "
            "или улучшить? Это товар, одежда, косметика или что-то другое?"
        ),
    },
    "text": {
        "name": "✍️ Описание + заголовок",
        "description": "Продающий заголовок и описание товара или услуги.",
        "question": (
            "Для какого товара или услуги нужно сделать заголовок и описание? "
            "Расскажи немного о своём предложении."
        ),
    },
    "custom_scripts": {
        "name": "💬 Скрипты для общения",
        "description": "Индивидуальные скрипты общения с клиентами.",
        "question": (
            "В какой сфере работаешь и для каких ситуаций нужны скрипты? "
            "Например, для первого контакта, продаж или работы с возражениями."
        ),
    },
    "ready_scripts": {
        "name": "📚 Готовые скрипты",
        "description": "Готовые сообщения для продаж и общения с клиентами.",
        "question": (
            "Для какой сферы бизнеса нужны готовые скрипты? "
            "И где общаешься с клиентами — в Telegram, WhatsApp или Instagram?"
        ),
    },
    "all": {
        "name": "🔥 Всё вместе",
        "description": "Фото Пак, описание, заголовок и скрипты.",
        "question": (
            "Расскажи о своём бизнесе и товарах или услугах. "
            "Подготовим для тебя полный комплект."
        ),
    },
    "telegram": {
        "name": "🤖 Разработка Telegram-бота",
        "description": "Разработка Telegram-ботов под задачи бизнеса.",
        "question": (
            "Какой бот тебе нужен? Например, бот для приёма заказов, "
            "продаж, консультаций, каталога товаров или автоматизации."
        ),
    },
}


def services_keyboard(keys=None):
    if keys is None:
        keys = list(SERVICES.keys())

    rows = []

    for key in keys:
        service = SERVICES[key]
        rows.append([
            InlineKeyboardButton(
                text=service["name"],
                callback_data=f"service:{key}"
            )
        ])

    rows.append([
        InlineKeyboardButton(
            text="📋 Посмотреть все услуги",
            callback_data="show_services"
        )
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def conversation_keyboard(selected=False, suggestions=None):
    rows = []

    if suggestions:
        for key in suggestions:
            if key in SERVICES:
                rows.append([
                    InlineKeyboardButton(
                        text=SERVICES[key]["name"],
                        callback_data=f"service:{key}"
                    )
                ])

    if selected:
        rows.append([
            InlineKeyboardButton(
                text="📝 Оставить заявку",
                callback_data="make_order"
            )
        ])

    rows.append([
        InlineKeyboardButton(
            text="📋 Все услуги",
            callback_data="show_services"
        )
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# --------------------------------------------------
# БАЗА ДАННЫХ
# --------------------------------------------------

def db():
    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            service TEXT NOT NULL,
            details TEXT NOT NULL,
            contact TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            user_id INTEGER PRIMARY KEY,
            added_at TEXT NOT NULL
        )
    """)

    now = datetime.now(timezone.utc).isoformat()

    conn.execute(
        "INSERT OR IGNORE INTO admins(user_id, added_at) VALUES (?, ?)",
        (OWNER_ID, now)
    )

    if ADMIN_ID and ADMIN_ID != OWNER_ID:
        conn.execute(
            "INSERT OR IGNORE INTO admins(user_id, added_at) VALUES (?, ?)",
            (ADMIN_ID, now)
        )

    conn.commit()
    return conn


def get_admin_ids():
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT user_id FROM admins ORDER BY user_id"
        ).fetchall()

    return [row[0] for row in rows]


def is_admin(user_id):
    return user_id in get_admin_ids()


def save_message(user_id, role, content):
    with closing(db()) as conn:
        conn.execute(
            """
            INSERT INTO messages(user_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                role,
                content,
                datetime.now(timezone.utc).isoformat()
            )
        )
        conn.commit()


def get_history(user_id, limit=16):
    with closing(db()) as conn:
        rows = conn.execute(
            """
            SELECT role, content
            FROM messages
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, limit)
        ).fetchall()

    return [
        {"role": role, "content": content}
        for role, content in reversed(rows)
    ]


def save_order(user_id, name, service, details, contact):
    with closing(db()) as conn:
        cur = conn.execute(
            """
            INSERT INTO orders(
                user_id, name, service, details, contact, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                name,
                service,
                details,
                contact,
                datetime.now(timezone.utc).isoformat()
            )
        )
        conn.commit()
        return cur.lastrowid


# --------------------------------------------------
# СОСТОЯНИЯ
# --------------------------------------------------

class OrderForm(StatesGroup):
    contact = State()


# --------------------------------------------------
# AI-МЕНЕДЖЕР
# --------------------------------------------------

SYSTEM_PROMPT = """
Ты — AI-менеджер студии SP Design AI.

Твоя задача — общаться с клиентами как настоящий вежливый,
компетентный и дружелюбный менеджер по продажам.

Пиши на русском языке, естественно, без канцелярита.
Не перегружай клиента длинными сообщениями.

УСЛУГИ SP DESIGN AI:

1. Фото Пак — создание фотопаков и улучшение готовых фотографий.
2. Описание + заголовок — продающие описания и заголовки.
3. Скрипты для общения — индивидуальные сценарии общения с клиентами.
4. Готовые скрипты — готовые сообщения для продаж и общения.
5. Всё вместе — полный комплект услуг.
6. Разработка Telegram-бота — боты для заказов, продаж,
   консультаций, каталогов и автоматизации.

ПРАВИЛА ОБЩЕНИЯ:

1. Сначала выясни, что именно нужно клиенту.
2. Не начинай разговор с навязывания всех услуг.
3. Предлагай только подходящие услуги.
4. Задавай по одному уточняющему вопросу за раз.
5. Учитывай предыдущие ответы клиента.
6. Если клиент выбрал услугу, помоги разобраться в деталях.
7. Для разработки Telegram-бота уточни необходимые функции,
   назначение и желаемые возможности.
8. Для фотопаков уточни товар, исходные фотографии,
   желаемый стиль и количество изображений.
9. Для текстов уточни товар, аудиторию и площадку размещения.
10. Для скриптов уточни сферу бизнеса и ситуации общения.
11. Если клиент хочет заказать услугу, предложи оформить заявку.
12. Не выдумывай цены, сроки, гарантии и возможности.
13. Если стоимость неизвестна, скажи, что она рассчитывается индивидуально.
14. Не утверждай, что изображения уже созданы автоматически:
    для этого требуется отдельный сервис генерации.
15. Не проси пароли, коды подтверждения и секретные данные.

Если клиент спрашивает о чём-то другом, отвечай по существу
и мягко возвращай разговор к его задаче.

Ты не робот с сухими ответами. Ты менеджер, который помогает
клиенту разобраться и подобрать подходящее решение.
"""


def detect_services(text):
    """Подбирает кнопки услуг по словам клиента."""

    text = text.lower()
    found = []

    keywords = {
        "photo": [
            "фото", "фотограф", "фотопак", "фотки",
            "изображен", "картинк", "ретуш", "фон"
        ],
        "text": [
            "описан", "заголов", "текст", "карточк",
            "товар", "объявлен"
        ],
        "custom_scripts": [
            "индивидуальн", "скрипт", "сценар",
            "возражен", "переписк"
        ],
        "ready_scripts": [
            "готовые скрипты", "готовый скрипт",
            "шаблоны сообщений", "готовые сообщения"
        ],
        "all": [
            "всё вместе", "все услуги", "полный комплект",
            "комплекс", "под ключ"
        ],
        "telegram": [
            "телеграм бот", "telegram бот", "тг бот",
            "бот для заказов", "создать бота",
            "разработка бота"
        ],
    }

    for key, words in keywords.items():
        if any(word in text for word in words):
            found.append(key)

    return found[:3]


async def ask_ai(user_id, user_text, selected_service=None):
    history = get_history(user_id)

    service_context = ""

    if selected_service in SERVICES:
        service_context = (
            "\nКлиент выбрал услугу: "
            + SERVICES[selected_service]["name"]
            + ". Учитывай этот выбор в разговоре."
        )

    result = await groq.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {
                "role": "system",
                "content": SYSTEM_PROMPT + service_context
            },
            *history
        ],
        temperature=0.7,
        max_tokens=900,
    )

    return (
        result.choices[0].message.content
        or "Расскажи немного подробнее, чтобы я мог помочь."
    )


# --------------------------------------------------
# СТАРТ
# --------------------------------------------------

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "Привет! 👋 Добро пожаловать в SP Design AI!\n\n"
        "Я помогу подобрать решение для твоего бизнеса: "
        "от создания фотопаков и продающих текстов до разработки Telegram-ботов.\n\n"
        "Расскажи, чем занимаешься и что хочешь получить. "
        "Я задам несколько вопросов и помогу подобрать подходящую услугу."
    )


# --------------------------------------------------
# ВЫБОР УСЛУГИ
# --------------------------------------------------

@dp.callback_query(F.data == "show_services")
async def show_services(callback: CallbackQuery):
    await callback.message.answer(
        "Вот все услуги SP Design AI. Выбери то, что тебя интересует:",
        reply_markup=services_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("service:"))
async def choose_service(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":", 1)[1]

    if key not in SERVICES:
        await callback.answer("Услуга не найдена.", show_alert=True)
        return

    service = SERVICES[key]

    await state.update_data(selected_service=key)

    await callback.message.answer(
        f"Отличный выбор! {service['name']}\n\n"
        f"{service['description']}\n\n"
        f"{service['question']}",
        reply_markup=conversation_keyboard(selected=True)
    )

    await callback.answer()


# --------------------------------------------------
# ОФОРМЛЕНИЕ ЗАЯВКИ
# --------------------------------------------------

@dp.callback_query(F.data == "make_order")
async def make_order(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    service_key = data.get("selected_service")

    if service_key not in SERVICES:
        await callback.message.answer(
            "Сначала расскажи, какая услуга тебя интересует, "
            "или выбери её в списке.",
            reply_markup=services_keyboard()
        )
        await callback.answer()
        return

    await state.set_state(OrderForm.contact)

    await callback.message.answer(
        "Отлично! Давай оформим заявку. 📝\n\n"
        "Напиши, пожалуйста, своё имя и удобный контакт для связи "
        "(например, Telegram или телефон).\n\n"
        "Не отправляй пароли и коды подтверждения."
    )

    await callback.answer()


@dp.message(OrderForm.contact)
async def order_contact(message: Message, state: FSMContext):
    contact = (message.text or "").strip()[:500]

    if not contact:
        await message.answer("Напиши, пожалуйста, имя и контакт текстом.")
        return

    data = await state.get_data()
    service_key = data.get("selected_service")

    if service_key not in SERVICES:
        await state.clear()
        await message.answer("Выбери услугу ещё раз через /start.")
        return

    service_name = SERVICES[service_key]["name"]

    history = get_history(message.from_user.id)

    details = "\n".join(
        item["content"]
        for item in history[-12:]
        if item["role"] == "user"
    )[-3000:]

    user = message.from_user
    order_id = save_order(
        user.id,
        user.full_name,
        service_name,
        details or "Дополнительные детали не указаны",
        contact
    )

    await state.clear()

    await message.answer(
        f"✅ Заявка №{order_id} отправлена!\n\n"
        "Спасибо за обращение в SP Design AI. "
        "Менеджер свяжется с тобой по указанному контакту."
    )

    admin_text = (
        f"🆕 НОВАЯ ЗАЯВКА №{order_id}\n\n"
        f"Услуга: {service_name}\n"
        f"Имя: {user.full_name}\n"
        f"Username: @{user.username or 'не указан'}\n"
        f"Telegram ID: {user.id}\n"
        f"Контакт: {contact}\n\n"
        f"Переписка клиента:\n{details}"
    )

    for admin_id in get_admin_ids():
        try:
            await bot.send_message(admin_id, admin_text)
        except Exception:
            logging.exception("Could not notify admin %s", admin_id)


# --------------------------------------------------
# УПРАВЛЕНИЕ АДМИНИСТРАТОРАМИ
# --------------------------------------------------

@dp.message(Command("addadmin"))
async def add_admin(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("⛔ Команда доступна только владельцу.")
        return

    parts = (message.text or "").split(maxsplit=1)

    if len(parts) != 2 or not parts[1].strip().isdigit():
        await message.answer("Использование: /addadmin TELEGRAM_ID")
        return

    new_id = int(parts[1].strip())

    with closing(db()) as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO admins(user_id, added_at) VALUES (?, ?)",
            (new_id, datetime.now(timezone.utc).isoformat())
        )
        conn.commit()

    if cur.rowcount:
        await message.answer(f"✅ Администратор {new_id} добавлен.")
    else:
        await message.answer("Этот пользователь уже администратор.")


@dp.message(Command("deladmin"))
async def delete_admin(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("⛔ Команда доступна только владельцу.")
        return

    parts = (message.text or "").split(maxsplit=1)

    if len(parts) != 2 or not parts[1].strip().isdigit():
        await message.answer("Использование: /deladmin TELEGRAM_ID")
        return

    target_id = int(parts[1].strip())

    if target_id == OWNER_ID:
        await message.answer("⛔ Главного владельца удалить нельзя.")
        return

    with closing(db()) as conn:
        cur = conn.execute(
            "DELETE FROM admins WHERE user_id = ?",
            (target_id,)
        )
        conn.commit()

    if cur.rowcount:
        await message.answer(f"✅ Администратор {target_id} удалён.")
    else:
        await message.answer("Такого администратора нет в списке.")


@dp.message(Command("admins"))
async def list_admins(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("⛔ Команда доступна только владельцу.")
        return

    ids = get_admin_ids()

    lines = [
        f"• {user_id}" + (
            " — главный владелец" if user_id == OWNER_ID else ""
        )
        for user_id in ids
    ]

    await message.answer("👥 Администраторы:\n" + "\n".join(lines))


# --------------------------------------------------
# ОТМЕНА
# --------------------------------------------------

@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Хорошо, отменил оформление заявки. "
        "Можем продолжить общение — расскажи, что тебе нужно."
    )


# --------------------------------------------------
# ОБЩЕНИЕ С AI
# --------------------------------------------------

@dp.message(F.text)
async def ai_chat(message: Message, state: FSMContext):
    user_text = (message.text or "").strip()

    if not user_text:
        return

    if len(user_text) > 4000:
        await message.answer(
            "Сообщение слишком длинное. Отправь его частями."
        )
        return

    user_id = message.from_user.id

    save_message(user_id, "user", user_text)

    data = await state.get_data()
    selected_service = data.get("selected_service")

    try:
        answer = await ask_ai(
            user_id,
            user_text,
            selected_service
        )

        save_message(user_id, "assistant", answer)

        # Подбираем кнопки по смыслу сообщения клиента и ответа ИИ.
        suggestions = detect_services(user_text + " " + answer)

        # Если услуга уже выбрана, показываем кнопку заявки.
        keyboard = conversation_keyboard(
            selected=selected_service in SERVICES,
            suggestions=suggestions
        )

        await message.answer(
            answer,
            reply_markup=keyboard
        )

    except Exception:
        logging.exception("Groq request failed")

        await message.answer(
            "Извини, сейчас у меня небольшая техническая заминка. "
            "Попробуй отправить сообщение ещё раз."
        )


# --------------------------------------------------
# ЗАПУСК
# --------------------------------------------------

async def main():
    with closing(db()):
        pass

    logging.info("SP Design AI is starting...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

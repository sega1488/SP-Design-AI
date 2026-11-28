import asyncio
import logging
import os
import sqlite3
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv
from groq import AsyncGroq

load_dotenv()
logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
DB_PATH = os.getenv("DB_PATH", "sp_design_ai.sqlite3")

if not BOT_TOKEN or not GROQ_API_KEY:
    raise RuntimeError("Set BOT_TOKEN and GROQ_API_KEY in environment variables.")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()
groq = AsyncGroq(api_key=GROQ_API_KEY)

SYSTEM_PROMPT = """Ты — SP Design AI, дерзкий, уверенный и остроумный менеджер студии.
Пиши по-русски, легко и понятно; допускай лёгкий сарказм, но не унижай клиента.
Помогай с продающими текстами, рекламными сообщениями и скриптами продаж.
Цены и сроки рассчитываются индивидуально после уточнения задачи.
Не выдумывай гарантии, кейсы, цены, сроки или факты о компании.
На запросы с контентом 18+ вежливо отказывай.
Если клиент хочет заказать услугу, предложи оставить заявку через меню.
"""

class OrderForm(StatesGroup):
    name = State()
    service = State()
    details = State()
    contact = State()

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        service TEXT NOT NULL,
        details TEXT NOT NULL,
        contact TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    conn.commit()
    return conn

def save_message(user_id: int, role: str, content: str):
    with db() as conn:
        conn.execute(
            "INSERT INTO messages(user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, content, datetime.now(timezone.utc).isoformat())
        )

def get_history(user_id: int, limit: int = 12):
    with db() as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (user_id, limit)
        ).fetchall()
    return [{"role": role, "content": content} for role, content in reversed(rows)]

def save_order(user_id, name, service, details, contact):
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO orders(user_id, name, service, details, contact, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (user_id, name, service, details, contact, datetime.now(timezone.utc).isoformat())
        )
        return cur.lastrowid

def menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🤖 Спросить ИИ"), KeyboardButton(text="🧩 Услуги")],
            [KeyboardButton(text="📝 Оставить заявку"), KeyboardButton(text="ℹ️ О проекте")],
        ],
        resize_keyboard=True
    )

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Привет! Я SP Design AI — помогаю превращать идеи в тексты, которые работают.\n\n"
        "Могу подготовить продающий текст, рекламное сообщение или скрипт продаж. "
        "Выбирай действие в меню.",
        reply_markup=menu()
    )

@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Заявку отменил. Если передумаешь — меню внизу.", reply_markup=menu())

@dp.message(F.text == "🧩 Услуги")
async def services(message: Message):
    await message.answer(
        "Что можем сделать:\n"
        "• Продающие тексты для товаров и услуг\n"
        "• Скрипты общения с клиентами\n"
        "• Рекламные сообщения и офферы\n"
        "• Улучшение готового текста\n\n"
        "Стоимость и сроки рассчитываются индивидуально.",
        reply_markup=menu()
    )

@dp.message(F.text == "ℹ️ О проекте")
async def about(message: Message):
    await message.answer(
        "SP Design AI — помощник по текстам и продажам.\n"
        "Можно получить черновик с помощью ИИ или отправить заявку. "
        "Финальные условия согласовываются с менеджером.",
        reply_markup=menu()
    )

@dp.message(F.text == "📝 Оставить заявку")
async def order_start(message: Message, state: FSMContext):
    await state.set_state(OrderForm.name)
    await message.answer("Как к тебе обращаться? Напиши имя или название компании.")

@dp.message(OrderForm.name)
async def order_name(message: Message, state: FSMContext):
    await state.update_data(name=(message.text or "")[:120])
    await state.set_state(OrderForm.service)
    await message.answer("Что нужно подготовить: продающий текст, скрипт продаж или рекламное сообщение?")

@dp.message(OrderForm.service)
async def order_service(message: Message, state: FSMContext):
    await state.update_data(service=(message.text or "")[:300])
    await state.set_state(OrderForm.details)
    await message.answer("Опиши задачу: что предлагаешь, кому и какой результат хочешь получить?")

@dp.message(OrderForm.details)
async def order_details(message: Message, state: FSMContext):
    await state.update_data(details=(message.text or "")[:3000])
    await state.set_state(OrderForm.contact)
    await message.answer("Оставь удобный контакт для связи. Не отправляй пароли или коды подтверждения.")

@dp.message(OrderForm.contact)
async def order_contact(message: Message, state: FSMContext):
    data = await state.get_data()
    contact = (message.text or "")[:300]
    order_id = save_order(message.from_user.id, data["name"], data["service"], data["details"], contact)
    await state.clear()
    await message.answer(f"Заявка №{order_id} отправлена менеджеру.", reply_markup=menu())
    if ADMIN_ID:
        user = message.from_user
        admin_text = (
            f"🆕 Заявка SP Design AI №{order_id}\n"
            f"Пользователь: {user.full_name} (@{user.username or 'нет'})\n"
            f"User ID: {user.id}\nИмя/компания: {data['name']}\n"
            f"Услуга: {data['service']}\nЗадача: {data['details']}\nКонтакт: {contact}"
        )
        try:
            await bot.send_message(ADMIN_ID, admin_text)
        except Exception:
            logging.exception("Could not notify admin")

@dp.message(F.text == "🤖 Спросить ИИ")
async def ask_ai_hint(message: Message):
    await message.answer("Напиши запрос следующим сообщением. Например: «Составь продающий текст для…»")

@dp.message(F.text)
async def ai_chat(message: Message):
    text = (message.text or "").strip()
    if not text:
        return
    if len(text) > 4000:
        await message.answer("Сократи сообщение до 4000 символов и отправь ещё раз.")
        return
    save_message(message.from_user.id, "user", text)
    try:
        history = get_history(message.from_user.id)
        result = await groq.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, *history],
            temperature=0.7,
            max_tokens=900,
        )
        answer = result.choices[0].message.content or "Не получилось сформировать ответ. Попробуй ещё раз."
        save_message(message.from_user.id, "assistant", answer)
        await message.answer(answer, reply_markup=menu())
    except Exception:
        logging.exception("Groq request failed")
        await message.answer("ИИ временно не отвечает. Попробуй чуть позже.", reply_markup=menu())

@dp.message()
async def fallback(message: Message):
    await message.answer("Пока понимаю текстовые сообщения. Выбери действие в меню.", reply_markup=menu())

async def main():
    db().close()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

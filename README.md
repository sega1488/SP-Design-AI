# SP Design AI

Telegram-бот на Python, aiogram 3 и Groq API.

## Возможности
- меню: ИИ, услуги, заявка и информация о проекте;
- генерация текстов и скриптов через Groq;
- SQLite-история диалогов и заявок;
- отправка заявок администратору;
- цены и сроки согласуются индивидуально.

## Переменные окружения
Задайте в Railway:
- `BOT_TOKEN` — токен Telegram-бота;
- `GROQ_API_KEY` — ключ Groq;
- `ADMIN_ID` — числовой Telegram ID администратора;
- `GROQ_MODEL` — по умолчанию `openai/gpt-oss-120b`.

Не добавляйте `.env` и секреты в GitHub.

## Запуск локально
```bash
pip install -r requirements.txt
python main.py
```

Для Railway используйте worker start command `python main.py`.

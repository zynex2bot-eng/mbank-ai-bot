
import os
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, HTTPException
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

logging.basicConfig(level=logging.INFO)
bot_app = None

LANGUAGES = {
    "uz": "Uzbek",
    "ru": "Russian",
    "ky": "Kyrgyz",
    "en": "English",
}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🇰🇬 Salom! MBANK AI BOT ga xush kelibsiz!\n\n"
        "🤖 Men MBANK AI BOT — sizning AI yordamchingizman.\n\n"
        "🌐 Tilni tanlash: /language\n"
        "💬 Savolingizni yozing!"
    )


async def language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🇺🇿 O‘zbekcha", callback_data="lang_uz")],
        [InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru")],
        [InlineKeyboardButton("🇰🇬 Кыргызча", callback_data="lang_ky")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
    ]

    await update.message.reply_text(
        "🌐 Tilni tanlang / Выберите язык:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def select_language(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    selected_code = query.data.replace("lang_", "")
    selected_language = LANGUAGES.get(selected_code)

    if selected_language:
        context.user_data["language"] = selected_language

        messages = {
            "uz": "✅ O‘zbek tili tanlandi!",
            "ru": "✅ Выбран русский язык!",
            "ky": "✅ Кыргыз тили тандалды!",
            "en": "✅ English selected!",
        }

        await query.edit_message_text(messages[selected_code])


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text

    if not GROQ_API_KEY:
        await update.message.reply_text("AI API kaliti topilmadi.")
        return

    language_name = context.user_data.get("language")

    if not language_name:
        await update.message.reply_text(
            "🌐 Avval tilni tanlang: /language"
        )
        return

    await update.message.chat.send_action("typing")

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": "openai/gpt-oss-20b",
        "messages": [
            {
                "role": "system",
                "content": (
                    "Your name is MBANK AI BOT. "
                    "Never identify yourself as ChatGPT. "
                    "You are an independent AI assistant, "
                    "not affiliated with any bank. "
                    f"Always reply in {language_name}. "
                    "Do not switch languages unless the user asks. "
                    "Understand Uzbek words correctly: "
                    "the word 'surat' means picture or image. "
                    "Never confuse Uzbek with Indonesian. "
                    "Do not claim to generate images, videos or voice "
                    "unless those features are connected. "
                    "Be friendly, clear and accurate."
                ),
            },
            {
                "role": "user",
                "content": user_text,
            },
        ],
        "temperature": 0.7,
        "max_completion_tokens": 1500,
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json=payload,
            )

        response.raise_for_status()
        data = response.json()

        answer = data["choices"][0]["message"]["content"]

        if not answer:
            answer = "Javob olinmadi. Qayta urinib ko‘ring."

        await update.message.reply_text(answer[:4000])

    except httpx.HTTPStatusError:
        logging.error("Groq API HTTP error: status=%s",
                      response.status_code)
        await update.message.reply_text(
            "AI xizmatida xatolik. Keyinroq urinib ko‘ring."
        )

    except Exception:
        logging.exception("AI chat error")
        await update.message.reply_text(
            "Xatolik yuz berdi. Iltimos, qayta urinib ko‘ring."
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_app

    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN topilmadi")

    if not WEBHOOK_URL:
        raise RuntimeError("WEBHOOK_URL topilmadi")

    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY topilmadi")

    bot_app = Application.builder().token(BOT_TOKEN).build()

    bot_app.add_handler(CommandHandler("start", start))
    bot_app.add_handler(CommandHandler("language", language))
    bot_app.add_handler(
        CallbackQueryHandler(select_language, pattern=r"^lang_")
    )
    bot_app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, chat)
    )

    await bot_app.initialize()
    await bot_app.start()

    await bot_app.bot.set_webhook(
        f"{WEBHOOK_URL.rstrip('/')}/webhook"
    )

    logging.info("MBANK AI BOT ishga tushdi")

    yield

    await bot_app.bot.delete_webhook()
    await bot_app.stop()
    await bot_app.shutdown()


app = FastAPI(lifespan=lifespan)


@app.post("/webhook")
async def webhook(request: Request):
    if bot_app is None:
        raise HTTPException(status_code=503, detail="Bot tayyor emas")

    data = await request.json()
    update = Update.de_json(data, bot_app.bot)
    await bot_app.process_update(update)

    return {"ok": True}


@app.get("/")
async def home():
    return {"status": "MBANK AI BOT ishlayapti"}

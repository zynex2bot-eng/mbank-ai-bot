
import os
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, HTTPException
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

logging.basicConfig(level=logging.INFO)
bot_app = None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🇰🇬 Salom! MBANK AI BOT ga xush kelibsiz!\n\n"
        "🤖 Men sizning AI yordamchingizman.\n"
        "Savolingizni yozing!"
    )


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text

    if not GROQ_API_KEY:
        await update.message.reply_text("AI API kaliti topilmadi.")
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
    "You are a multilingual AI assistant. "
    "Detect the user's actual language from the full message. "
    "If the user writes Uzbek in Latin script, reply in Uzbek Latin. "
    "If the user writes Uzbek in Cyrillic, reply in Uzbek Cyrillic. "
    "If the user writes Russian, reply in Russian. "
    "If the user writes Kyrgyz, reply in Kyrgyz. "
    "Never confuse Uzbek words with Indonesian words. "
    "In Uzbek, 'surat' means picture or image. "
    "Be friendly, clear and accurate."
),
            },
            {"role": "user", "content": user_text},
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

    except httpx.HTTPStatusError as error:
        logging.error("Groq API error: %s", error.response.text)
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
    bot_app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, chat)
    )

    await bot_app.initialize()
    await bot_app.start()
    await bot_app.bot.set_webhook(
        f"{WEBHOOK_URL.rstrip('/')}/webhook"
    )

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

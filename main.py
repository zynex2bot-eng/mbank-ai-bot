
import os
import logging
from contextlib import asynccontextmanager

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

logging.basicConfig(level=logging.INFO)
bot_app = None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🇰🇬 Salom! MBANK AI BOT ga xush kelibsiz!\n\n"
        "🤖 Men sizning AI yordamchingizman.\n"
        "Savolingizni yozing!"
    )


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 AI tizimi hozir sozlanmoqda. Tez orada tayyor bo‘ladi!"
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_app

    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN topilmadi")

    if not WEBHOOK_URL:
        raise RuntimeError("WEBHOOK_URL topilmadi")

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

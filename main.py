
import os
import logging
import base64
from io import BytesIO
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
CF_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")
CF_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")

logging.basicConfig(level=logging.INFO)
bot_app = None

LANGUAGES = {
    "uz": "Uzbek",
    "ru": "Russian",
    "ky": "Kyrgyz",
    "en": "English",
}

IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"


def is_image_request(text):
    text = text.lower()

    phrases = [
        "rasm yarat", "rasm chiz", "rasm yasab",
        "rasm qilib ber", "rasmini yarat", "surat yarat",
        "surat chiz", "surat qilib ber", "rasm generatsiya",
        "нарисуй", "создай изображение",
        "сгенерируй изображение", "создай картинку",
        "сделай картинку", "нарисуй мне",
        "сүрөт тарт", "сүрөт жаратып", "сүрөт жасап",
        "generate image", "create an image",
        "make a picture", "draw me",
    ]

    return any(phrase in text for phrase in phrases)


async def generate_image(prompt):
    if not CF_TOKEN or not CF_ACCOUNT_ID:
        raise RuntimeError("Cloudflare sozlamalari topilmadi")

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{CF_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    )

    headers = {
        "Authorization": f"Bearer {CF_TOKEN}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=180) as client:
        response = await client.post(
            url,
            headers=headers,
            json={"prompt": prompt[:2000]},
        )

    response.raise_for_status()
    data = response.json()

    if not data.get("success"):
        raise RuntimeError("Cloudflare rasm yaratishda xato berdi")

    image_data = data.get("result", {}).get("image")

    if not image_data:
        raise RuntimeError("Rasm javobi olinmadi")

    return base64.b64decode(image_data)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🇰🇬 MBANK AI BOT га хуш келибсиз!\n\n"
        "🤖 Мен сизнинг AI ёрдамчингизман.\n"
        "🌐 Тилни танлаш: /language\n"
        "💬 Саволингизни ёзинг!\n\n"
        "🎭 Стикер сақлаш учун менга стикер юборинг."
    )


async def language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🇺🇿 O‘zbekcha", callback_data="lang_uz")],
        [InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru")],
        [InlineKeyboardButton("🇰🇬 Кыргызча", callback_data="lang_ky")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
    ]

    await update.message.reply_text(
        "🌐 Тилни танланг / Выберите язык:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def select_language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    code = query.data.replace("lang_", "")

    if code in LANGUAGES:
        context.user_data["language"] = LANGUAGES[code]

        messages = {
            "uz": "✅ O‘zbek tili tanlandi!",
            "ru": "✅ Выбран русский язык!",
            "ky": "✅ Кыргыз тили тандалды!",
            "en": "✅ English selected!",
        }

        await query.edit_message_text(messages[code])


async def save_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["reply_sticker_id"] = update.message.sticker.file_id

    await update.message.reply_text(
        "✅ Стикер сақланди! Энди жавобларимдан кейин "
        "шу стикерни ҳам юбораман. 🎭"
    )


async def no_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("reply_sticker_id", None)
    await update.message.reply_text("✅ Стикер юбориш ўчирилди.")


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text

    language_name = context.user_data.get("language")

    if not language_name:
        await update.message.reply_text(
            "🌐 Аввал тилни танланг: /language"
        )
        return

    await update.message.chat.send_action("typing")

    # Расм яратиш
    if is_image_request(user_text):
        try:
            image_bytes = await generate_image(user_text)

            photo = BytesIO(image_bytes)
            photo.name = "generated_image.jpg"

            await update.message.reply_photo(
                photo=photo,
                caption="🎨 Расмингиз тайёр!",
            )

            sticker_id = context.user_data.get("reply_sticker_id")
            if sticker_id:
                await update.message.reply_sticker(sticker=sticker_id)

        except httpx.HTTPStatusError as error:
            logging.error(
                "Cloudflare image API error: %s",
                error.response.status_code,
            )
            await update.message.reply_text(
                "Расм яратиш хизматида хатолик. Кейинроқ уриниб кўринг."
            )

        except Exception:
            logging.exception("Image generation error")
            await update.message.reply_text(
                "Расм яратиб бўлмади. API созламаларини текширинг."
            )

        return

    # Оддий AI жавоби
    if not GROQ_API_KEY:
        await update.message.reply_text("AI API калити топилмади.")
        return

    system_prompt = (
        "Your name is MBANK AI BOT. "
        "You are an independent AI assistant, not affiliated with any bank. "
        f"Always reply in {language_name}. "
        "Your boss is Насиров Рома. "
        "If asked who your boss is, answer in the selected language. "
        "If Russian, answer exactly: Мой босс — Насиров Рома. 🫡 "
        "Write naturally, warmly and confidently. "
        "Use short paragraphs and a few relevant emojis. "
        "Understand Uzbek correctly: 'surat' means picture or image. "
        "Never confuse Uzbek with Indonesian. "
        "Do not claim to generate images unless the image feature is used."
    )

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": "openai/gpt-oss-20b",
        "messages": [
            {"role": "system", "content": system_prompt},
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
            answer = "Жавоб олинмади. Қайта уриниб кўринг."

        await update.message.reply_text(answer[:4000])

        sticker_id = context.user_data.get("reply_sticker_id")
        if sticker_id:
            await update.message.reply_sticker(sticker=sticker_id)

    except httpx.HTTPStatusError as error:
        logging.error("Groq API HTTP error: %s", error.response.status_code)
        await update.message.reply_text(
            "AI хизматida хатолик. Кейинроқ уриниб кўринг."
        )

    except Exception:
        logging.exception("AI chat error")
        await update.message.reply_text(
            "Хатолик юз берди. Илтимос, қайта уриниб кўринг."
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
    bot_app.add_handler(CommandHandler("nosticker", no_sticker))

    bot_app.add_handler(
        CallbackQueryHandler(select_language, pattern=r"^lang_")
    )
    bot_app.add_handler(
        MessageHandler(filters.Sticker.ALL, save_sticker)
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

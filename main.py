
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

# ENVIRONMENT VARIABLES
BOT_TOKEN = os.getenv("BOT_TOKEN")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
CF_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")
CF_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")

IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot_app = None

LANGUAGES = {
    "uz": "Uzbek",
    "ru": "Russian",
    "ky": "Kyrgyz",
    "en": "English",
}


# IMAGE REQUEST DETECTION
def is_image_request(text):
    text = text.lower().strip()

    phrases = [
        "rasm yarat",
        "rasm chiz",
        "rasm yasab",
        "rasm qilib ber",
        "rasmini yarat",
        "surat yarat",
        "surat chiz",
        "surat qilib ber",
        "rasm generatsiya",
        "нарисуй",
        "создай изображение",
        "сгенерируй изображение",
        "создай картинку",
        "сделай картинку",
        "нарисуй мне",
        "сүрөт тарт",
        "сүрөт жаратып",
        "сүрөт жасап",
        "generate image",
        "create an image",
        "make a picture",
        "draw me",
    ]

    return any(phrase in text for phrase in phrases)


# CLOUDFLARE IMAGE GENERATION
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
        logger.error("Cloudflare API returned unsuccessful response")
        raise RuntimeError("Cloudflare API xatosi")

    image_data = data.get("result", {}).get("image")

    if not image_data:
        raise RuntimeError("Rasm javobi olinmadi")

    return base64.b64decode(image_data)


# START COMMAND
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🇰🇬 MBANK AI BOT ga xush kelibsiz!\n\n"
        "🤖 Men mustaqil AI yordamchisiman, bankning rasmiy boti emasman.\n"
        "🌐 Tilni tanlash: /language\n"
        "💬 Savolingizni yozing!\n"
        "🎨 Rasm yaratish uchun: «Mashina rasmini yarat»\n\n"
        "🎭 Stiker saqlash uchun menga stiker yuboring."
    )


# LANGUAGE MENU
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


# SAVE STICKER
async def save_sticker(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    context.user_data["reply_sticker_id"] = update.message.sticker.file_id

    await update.message.reply_text(
        "✅ Stiker saqlandi! Endi javoblarimdan keyin "
        "shu stikerni ham yuboraman. 🎭"
    )


# DISABLE STICKER
async def no_sticker(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    context.user_data.pop("reply_sticker_id", None)

    await update.message.reply_text(
        "✅ Stiker yuborish o‘chirildi."
    )


# MAIN CHAT
async def chat(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    user_text = update.message.text

    language_name = context.user_data.get("language")

    if not language_name:
        await update.message.reply_text(
            "🌐 Avval tilni tanlang: /language"
        )
        return

    await update.message.chat.send_action("typing")

    # IMAGE GENERATION
    if is_image_request(user_text):
        if not CF_TOKEN or not CF_ACCOUNT_ID:
            await update.message.reply_text(
                "Cloudflare sozlamalari topilmadi. "
                "Administrator API sozlamalarini tekshirishi kerak."
            )
            return

        try:
            await update.message.reply_text(
                "🎨 Rasm tayyorlanmoqda. Biroz kuting..."
            )

            image_bytes = await generate_image(user_text)

            photo = BytesIO(image_bytes)
            photo.name = "generated_image.png"

            await update.message.reply_photo(
                photo=photo,
                caption="🎨 Rasmingiz tayyor!",
            )

            sticker_id = context.user_data.get("reply_sticker_id")

            if sticker_id:
                await update.message.reply_sticker(
                    sticker=sticker_id
                )

        except httpx.HTTPStatusError as error:
            logger.error(
                "Cloudflare HTTP error: %s",
                error.response.status_code,
            )

            await update.message.reply_text(
                "❌ Rasm yaratish xizmatida xatolik. "
                "Keyinroq qayta urinib ko‘ring."
            )

        except Exception:
            logger.exception("Image generation error")

            await update.message.reply_text(
                "❌ Rasm yaratilmadi. Cloudflare sozlamalarini tekshiring."
            )

        return

    # NORMAL AI CHAT
    if not GROQ_API_KEY:
        await update.message.reply_text(
            "AI API kaliti topilmadi."
        )
        return

    system_prompt = (
        "Your name is MBANK AI BOT. "
        "You are an independent AI assistant, "
        "not affiliated with any bank. "
        f"Always reply in {language_name}. "
        "Your boss is Насиров Рома. "
        "If asked who your boss is, answer in the selected language. "
        "If Russian, answer exactly: Мой босс — Насиров Рома. 🫡 "
        "Write naturally, warmly and confidently. "
        "Use short paragraphs and a few relevant emojis. "
        "Understand Uzbek correctly. "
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
            {
                "role": "system",
                "content": system_prompt,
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

        sticker_id = context.user_data.get("reply_sticker_id")

        if sticker_id:
            await update.message.reply_sticker(
                sticker=sticker_id
            )

    except httpx.HTTPStatusError as error:
        logger.error(
            "Groq API HTTP error: %s",
            error.response.status_code,
        )

        await update.message.reply_text(
            "AI xizmatida xatolik. Keyinroq urinib ko‘ring."
        )

    except Exception:
        logger.exception("AI chat error")

        await update.message.reply_text(
            "Xatolik yuz berdi. Iltimos, qayta urinib ko‘ring."
        )


# FASTAPI LIFESPAN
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

    bot_app.add_handler(
        CommandHandler("start", start)
    )

    bot_app.add_handler(
        CommandHandler("language", language)
    )

    bot_app.add_handler(
        CommandHandler("nosticker", no_sticker)
    )

    bot_app.add_handler(
        CallbackQueryHandler(
            select_language,
            pattern=r"^lang_",
        )
    )

    bot_app.add_handler(
        MessageHandler(
            filters.Sticker.ALL,
            save_sticker,
        )
    )

    bot_app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            chat,
        )
    )

    await bot_app.initialize()
    await bot_app.start()

    await bot_app.bot.set_webhook(
        f"{WEBHOOK_URL.rstrip('/')}/webhook"
    )

    logger.info("MBANK AI BOT ishga tushdi")

    yield

    await bot_app.bot.delete_webhook()
    await bot_app.stop()
    await bot_app.shutdown()


# FASTAPI APP
app = FastAPI(lifespan=lifespan)


@app.post("/webhook")
async def webhook(request: Request):
    if bot_app is None:
        raise HTTPException(
            status_code=503,
            detail="Bot tayyor emas",
        )

    data = await request.json()

    update = Update.de_json(
        data,
        bot_app.bot,
    )

    await bot_app.process_update(update)

    return {"ok": True}


@app.get("/")
async def home():
    return {
        "status": "MBANK AI BOT ishlayapti"
    }

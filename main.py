
import os
import logging
import base64
import re
from io import BytesIO
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Request, HTTPException
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# =====================================
# ENVIRONMENT VARIABLES
# =====================================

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

PLANS = {
    "pro": {
        "name": "PRO",
        "stars": 30,
    },
    "premium": {
        "name": "PREMIUM",
        "stars": 50,
    },
}


# =====================================
# IMAGE REQUEST DETECTION
# =====================================

IMAGE_WORDS = [
    "rasm", "surat", "rasmini", "suratini",
    "rasm yarat", "rasm chiz", "surat yarat",
    "surat chiz", "rasm qilib ber",
    "rasm yasab ber", "rasm generatsiya",
    "foto", "фото", "фотографию",
    "картинку", "изображение",
    "нарисуй", "создай изображение",
    "сгенерируй изображение", "создай картинку",
    "сделай картинку", "сделай фото",
    "сгенерируй фото", "нарисуй мне",
    "сүрөт", "сүрөт тарт", "сүрөт жаса",
    "generate image", "create an image",
    "make a picture", "draw me",
]


def is_image_request(text):
    text = text.lower().strip()
    return any(word in text for word in IMAGE_WORDS)


def has_image_subject(text):
    words = text.lower().split()

    generic = {
        "rasm", "surat", "foto", "фото",
        "сделай", "нарисуй", "картинку",
        "изображение", "yarat", "chiz",
        "yasab", "ber", "qilib", "сүрөт", "тарт",
    }

    return any(
        re.search(r"[a-zа-яёәғқңөұүһ]", word)
        and word not in generic
        and len(word) > 2
        for word in words
    )


def improve_image_prompt(user_text):
    return (
        "Create one high-quality image that accurately follows "
        "the user's request. Preserve the requested subject, "
        "object, vehicle, color and setting. "
        "Do not add unrelated objects. "
        "Photorealistic, detailed, high quality. "
        "User request: " + user_text.strip()
    )


# =====================================
# CLOUDFLARE IMAGE GENERATION
# =====================================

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
        raise RuntimeError("Cloudflare API xatosi")

    image_data = data.get("result", {}).get("image")

    if not image_data:
        raise RuntimeError("Rasm javobi olinmadi")

    return base64.b64decode(image_data)


# =====================================
# START
# =====================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.effective_user.first_name or "User"

    keyboard = [
        [
            InlineKeyboardButton("🇷🇺 Русский язык", callback_data="lang_ru"),
            InlineKeyboardButton("🇺🇿 O‘zbek tili", callback_data="lang_uz"),
        ],
        [
            InlineKeyboardButton("🇰🇬 Кыргыз тили", callback_data="lang_ky"),
            InlineKeyboardButton("🇬🇧 English", callback_data="lang_en"),
        ],
    ]

    await update.message.reply_text(
        f"👋 Привет, {name}!\n\n"
        "Добро пожаловать в MBANK AI BOT! 👑\n\n"
        "🌐 Выберите язык ниже:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


# =====================================
# LANGUAGE
# =====================================

async def language(update, context):
    keyboard = [
        [
            InlineKeyboardButton("🇷🇺 Русский", callback_data="lang_ru"),
            InlineKeyboardButton("🇺🇿 O‘zbekcha", callback_data="lang_uz"),
        ],
        [
            InlineKeyboardButton("🇰🇬 Кыргызча", callback_data="lang_ky"),
            InlineKeyboardButton("🇬🇧 English", callback_data="lang_en"),
        ],
    ]

    await update.message.reply_text(
        "🌐 Tilni tanlang / Выберите язык:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def select_language(update, context):
    query = update.callback_query
    await query.answer()

    code = query.data.replace("lang_", "")

    if code not in LANGUAGES:
        return

    context.user_data["language"] = LANGUAGES[code]

    messages = {
        "uz": "✅ O‘zbek tili tanlandi!\n💬 Savolingizni yozing.",
        "ru": "✅ Выбран русский язык!\n💬 Напишите свой вопрос.",
        "ky": "✅ Кыргыз тили тандалды!\n💬 Сурооңузду жазыңыз.",
        "en": "✅ English selected!\n💬 Write your question.",
    }

    await query.edit_message_text(messages[code])


# =====================================
# TEACH PLANS
# =====================================

async def teach(update, context):
    keyboard = [
        [
            InlineKeyboardButton(
                "1️⃣ FREE — Бесплатно",
                callback_data="teach_free",
            )
        ],
        [
            InlineKeyboardButton(
                "2️⃣ PRO — 30 ⭐ (TEST)",
                callback_data="teach_pro",
            )
        ],
        [
            InlineKeyboardButton(
                "3️⃣ PREMIUM — 50 ⭐ (TEST)",
                callback_data="teach_premium",
            )
        ],
    ]

    await update.message.reply_text(
        "🎓 MBANK AI BOT — TEACH\n\n"
        "🌍 Изучайте иностранные языки вместе с AI!\n\n"
        "1️⃣ FREE — БЕСПЛАТНО\n"
        "• Изучение языков\n"
        "• Общение с AI\n"
        "• Грамматика и простые тесты\n"
        "• Новые слова\n\n"
        "2️⃣ PRO — 30 ⭐\n"
        "• Ежедневные задания\n"
        "• Больше уроков\n"
        "• Увеличенные лимиты\n"
        "• Дополнительные тесты\n\n"
        "3️⃣ PREMIUM — 50 ⭐\n"
        "• Полная программа обучения\n"
        "• Итоговый экзамен\n"
        "• Подготовка к IELTS\n"
        "• Пробный IELTS-тест\n"
        "• Сертификат курса\n\n"
        "⚠️ TEST — без списания Stars.\n"
        "👇 Выберите тариф:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def teach_select(update, context):
    query = update.callback_query
    await query.answer()

    user_id = str(query.from_user.id)

    if query.data == "teach_free":
        context.user_data["course_plan"] = "FREE"
        context.user_data["course_completed"] = False

        await query.edit_message_text(
            "✅ FREE курс активирован!\n\n"
            "📚 Вы можете изучать языки бесплатно.\n"
            "Выберите язык через /language."
        )
        return

    plan_key = query.data.replace("teach_", "")

    if plan_key not in PLANS:
        await query.edit_message_text("Тариф не найден.")
        return

    plan = PLANS[plan_key]

    # TEST MODE: no Stars are charged.
    context.user_data["course_plan"] = plan["name"]
    context.user_data["course_completed"] = False
    context.user_data["course_started"] = (
        datetime.now(timezone.utc).isoformat()
    )
    context.user_data["payment_status"] = "TEST_ONLY"

    await query.edit_message_text(
        f"🧪 ТЕСТОВЫЙ РЕЖИМ\n\n"
        f"Выбран тариф: {plan['name']}\n"
        f"Стоимость тарифа: {plan['stars']} ⭐\n\n"
        "Реальное списание Stars не выполнялось.\n"
        "Курс активирован только для проверки функций.\n\n"
        "Посмотреть статус: /mycourse"
    )


# =====================================
# COURSE STATUS
# =====================================

async def my_course(update, context):
    plan = context.user_data.get("course_plan")

    if not plan:
        await update.message.reply_text(
            "📚 У вас пока нет активного курса.\n"
            "Откройте /teach."
        )
        return

    completed = context.user_data.get("course_completed", False)
    status = "Завершён" if completed else "Активен"

    payment_status = context.user_data.get(
        "payment_status",
        "Бесплатный курс",
    )

    await update.message.reply_text(
        "🎓 МОЙ КУРС\n\n"
        f"Тариф: {plan}\n"
        f"Статус: {status}\n"
        f"Режим: {payment_status}\n\n"
        "Для обучения напишите свой вопрос AI."
    )


# =====================================
# HELP
# =====================================

async def help_command(update, context):
    await update.message.reply_text(
        "🤖 MBANK AI BOT — Что я могу сделать?\n\n"
        "💬 Ответить на вопросы\n"
        "🌐 Помочь изучать языки\n"
        "📚 Объяснить грамматику\n"
        "📝 Дать тесты и упражнения\n"
        "🎓 Подготовить к IELTS\n"
        "🎨 Создать изображения\n"
        "🎭 Отправлять сохранённые стикеры\n\n"
        "Команды:\n"
        "/start — Главное меню\n"
        "/language — Выбор языка\n"
        "/teach — Тарифы обучения\n"
        "/mycourse — Мой курс\n"
        "/help — Помощь\n"
        "/nosticker — Отключить стикер\n\n"
        "ℹ️ Это независимый AI-помощник, "
        "не официальный сервис банка."
    )


# =====================================
# STICKERS
# =====================================

async def save_sticker(update, context):
    context.user_data["reply_sticker_id"] = update.message.sticker.file_id

    await update.message.reply_text(
        "✅ Stiker saqlandi! Endi javoblarimdan keyin "
        "shu stikerni ham yuboraman. 🎭"
    )


async def no_sticker(update, context):
    context.user_data.pop("reply_sticker_id", None)

    await update.message.reply_text(
        "✅ Stiker yuborish o‘chirildi."
    )


# =====================================
# MAIN AI CHAT
# =====================================

async def chat(update, context):
    user_text = update.message.text.strip()
    language_name = context.user_data.get("language")

    if not language_name:
        await update.message.reply_text(
            "🌐 Avval tilni tanlang: /language"
        )
        return

    await update.message.chat.send_action("typing")

    # IMAGE GENERATION
    if is_image_request(user_text):

        if not has_image_subject(user_text):
            clarification = {
                "Uzbek": "📷 Qanday rasm yaratib beray? "
                         "Masalan: qora BMW M5 yoki tog‘ manzarasi.",
                "Russian": "📷 Какую картинку создать? "
                          "Например: чёрный BMW M5 или горный пейзаж.",
                "Kyrgyz": "📷 Кандай сүрөт керек? "
                          "Мисалы: кара BMW M5 же тоо көрүнүшү.",
                "English": "📷 What image should I create? "
                           "For example: a black BMW M5 or a mountain landscape.",
            }

            await update.message.reply_text(
                clarification.get(language_name, clarification["Uzbek"])
            )
            return

        try:
            await update.message.reply_text(
                "🎨 Rasm tayyorlanmoqda. Biroz kuting..."
            )

            image_bytes = await generate_image(
                improve_image_prompt(user_text)
            )

            photo = BytesIO(image_bytes)
            photo.name = "generated_image.png"

            await update.message.reply_photo(
                photo=photo,
                caption="🎨 Rasmingiz tayyor!",
            )

            sticker_id = context.user_data.get("reply_sticker_id")

            if sticker_id:
                await update.message.reply_sticker(sticker=sticker_id)

        except httpx.HTTPStatusError as error:
            logger.error(
                "Cloudflare HTTP error: %s",
                error.response.status_code,
            )
            await update.message.reply_text(
                "❌ Rasm yaratish xizmatida xatolik. Keyinroq urinib ko‘ring."
            )

        except Exception:
            logger.exception("Image generation error")
            await update.message.reply_text(
                "❌ Rasm yaratilmadi. Cloudflare sozlamalarini tekshiring."
            )

        return

    # NORMAL AI CHAT
    if not GROQ_API_KEY:
        await update.message.reply_text("AI API kaliti topilmadi.")
        return

    system_prompt = (
        "Your name is MBANK AI BOT. "
        "You are an independent AI assistant, not affiliated with any bank. "
        f"Always reply in {language_name}. "
        "Understand Uzbek, Russian, Kyrgyz and English correctly. "
        "Never confuse Uzbek with Indonesian. "
        "Help users learn languages, grammar, vocabulary and IELTS. "
        "Give practice exercises and explain answers. "
        "Do not claim to issue official IELTS certificates or scores. "
        "Write naturally and clearly. "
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
            answer = "Javob olinmadi. Qayta urinib ko‘ring."

        await update.message.reply_text(answer[:4000])

        sticker_id = context.user_data.get("reply_sticker_id")

        if sticker_id:
            await update.message.reply_sticker(sticker=sticker_id)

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
            "Xatolik yuz berdi. Qayta urinib ko‘ring."
        )


# =====================================
# FASTAPI LIFESPAN
# =====================================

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
    bot_app.add_handler(CommandHandler("teach", teach))
    bot_app.add_handler(CommandHandler("mycourse", my_course))
    bot_app.add_handler(CommandHandler("help", help_command))

    bot_app.add_handler(
        CallbackQueryHandler(select_language, pattern=r"^lang_")
    )

    bot_app.add_handler(
        CallbackQueryHandler(teach_select, pattern=r"^teach_")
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

    logger.info("MBANK AI BOT ishga tushdi")

    yield

    await bot_app.bot.delete_webhook()
    await bot_app.stop()
    await bot_app.shutdown()


# =====================================
# FASTAPI APP
# =====================================

app = FastAPI(lifespan=lifespan)


@app.post("/webhook")
async def webhook(request: Request):
    if bot_app is None:
        raise HTTPException(
            status_code=503,
            detail="Bot tayyor emas",
        )

    data = await request.json()
    update = Update.de_json(data, bot_app.bot)

    await bot_app.process_update(update)

    return {"ok": True}


@app.get("/")
async def home():
    return {"status": "MBANK AI BOT ishlayapti"}

import asyncio
import os
import re
import json
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.fsm.storage.memory import MemoryStorage
import yt_dlp
from shazamio import Shazam
import aiohttp
import tempfile

# ==================== CONFIG ====================
BOT_TOKEN = "8968271886:AAGdUbgPRwblpwZuziR61Hd5aHOtxGnwoUg"
ADMIN_ID = 8667043322
CHANNEL_ID = "@trackzy_channel"  # O'zgartiring
DAILY_FREE_LIMIT = 5  # Tekin foydalanuvchilarga kuniga 5 ta

# ==================== DATABASE ====================
def init_db():
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            language TEXT DEFAULT 'uz',
            is_premium INTEGER DEFAULT 0,
            premium_until TEXT,
            daily_count INTEGER DEFAULT 0,
            last_reset TEXT,
            joined_at TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
    user = c.fetchone()
    conn.close()
    return user

def add_user(user_id, username, full_name):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    now = datetime.now().isoformat()
    c.execute("""
        INSERT OR IGNORE INTO users (user_id, username, full_name, joined_at, last_reset)
        VALUES (?, ?, ?, ?, ?)
    """, (user_id, username, full_name, now, now))
    conn.commit()
    conn.close()

def get_language(user_id):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("SELECT language FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else "uz"

def set_language(user_id, lang):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("UPDATE users SET language=? WHERE user_id=?", (lang, user_id))
    conn.commit()
    conn.close()

def is_premium(user_id):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("SELECT is_premium, premium_until FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return False
    if row[0] == 1:
        if row[1] and datetime.fromisoformat(row[1]) > datetime.now():
            return True
        else:
            # Muddati o'tgan
            conn = sqlite3.connect("trackzy.db")
            c = conn.cursor()
            c.execute("UPDATE users SET is_premium=0 WHERE user_id=?", (user_id,))
            conn.commit()
            conn.close()
    return False

def set_premium(user_id, days=30):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    until = (datetime.now() + timedelta(days=days)).isoformat()
    c.execute("UPDATE users SET is_premium=1, premium_until=? WHERE user_id=?", (until, user_id))
    conn.commit()
    conn.close()

def check_limit(user_id):
    """Kunlik limitni tekshirish. True = ruxsat, False = limit tugagan"""
    if is_premium(user_id):
        return True
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("SELECT daily_count, last_reset FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return True
    count, last_reset = row
    if last_reset:
        last_dt = datetime.fromisoformat(last_reset)
        if datetime.now() - last_dt > timedelta(days=1):
            # Reset
            conn = sqlite3.connect("trackzy.db")
            c = conn.cursor()
            c.execute("UPDATE users SET daily_count=0, last_reset=? WHERE user_id=?",
                      (datetime.now().isoformat(), user_id))
            conn.commit()
            conn.close()
            return True
    return count < DAILY_FREE_LIMIT

def increment_count(user_id):
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("UPDATE users SET daily_count=daily_count+1 WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

def get_stats():
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users")
    total = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM users WHERE is_premium=1")
    premium = c.fetchone()[0]
    conn.close()
    return total, premium

# ==================== TRANSLATIONS ====================
TEXTS = {
    "uz": {
        "welcome": "🎵 <b>Trackzy</b> ga xush kelibsiz!\n\nMen sizga yordam bera olaman:\n• 🔗 Link yuboring → video/musiqa ma'lumoti\n• 🎤 Audio/ovozli xabar → musiqa nomi\n• 📱 YouTube, TikTok, Instagram, Facebook\n\n/help — yordam\n/premium — obuna\n/language — til",
        "help": "📖 <b>Yordam</b>\n\n🔗 <b>Link yuborish:</b>\nYouTube, TikTok, Instagram, Facebook linkini yuboring\n\n🎵 <b>Musiqa tanish:</b>\nOvozli xabar yoki audio fayl yuboring\n\n💎 <b>Premium:</b>\nKuniga cheksiz so'rov + tezkor javob\n\n📊 <b>Tekin limit:</b>\nKuniga {limit} ta so'rov",
        "premium_info": "💎 <b>Premium obuna</b>\n\n✅ Cheksiz so'rovlar\n✅ Tezkor javob\n✅ Reklama yo'q\n\n💰 <b>Narx:</b>\n• 1 oy — 15,000 so'm\n• 3 oy — 35,000 so'm\n• 1 yil — 99,000 so'm\n\nTo'lov uchun admin bilan bog'laning: @trackzy_admin",
        "limit_reached": "⚠️ Kunlik limitingiz tugadi ({limit} ta).\n\n💎 <b>Premium</b> oling — cheksiz foydalaning!\n/premium",
        "processing": "⏳ Tekshirilmoqda...",
        "not_found": "❌ Ma'lumot topilmadi. Boshqa link yoki audio yuboring.",
        "language_choose": "🌍 Tilni tanlang:",
        "lang_set": "✅ Til o'zgartirildi!",
        "admin_stats": "📊 <b>Statistika</b>\n\nJami foydalanuvchilar: {total}\nPremium: {premium}",
        "subscribe_required": "📢 Botdan foydalanish uchun kanalga obuna bo'ling:\n{channel}\n\nObuna bo'lgach /start bosing.",
    },
    "uz_lat": {
        "welcome": "🎵 <b>Trackzy</b> ga xush kelibsiz!\n\nMen sizga yordam bera olaman:\n• 🔗 Link yuboring → video/musiqa ma'lumoti\n• 🎤 Audio/ovozli xabar → musiqa nomi\n• 📱 YouTube, TikTok, Instagram, Facebook\n\n/help — yordam\n/premium — obuna\n/language — til",
        "help": "📖 <b>Yordam</b>\n\n🔗 <b>Link yuborish:</b>\nYouTube, TikTok, Instagram, Facebook linkini yuboring\n\n🎵 <b>Musiqa tanish:</b>\nOvozli xabar yoki audio fayl yuboring\n\n💎 <b>Premium:</b>\nKuniga cheksiz so'rov + tezkor javob\n\n📊 <b>Tekin limit:</b>\nKuniga {limit} ta so'rov",
        "premium_info": "💎 <b>Premium obuna</b>\n\n✅ Cheksiz so'rovlar\n✅ Tezkor javob\n✅ Reklama yo'q\n\n💰 <b>Narx:</b>\n• 1 oy — 15,000 so'm\n• 3 oy — 35,000 so'm\n• 1 yil — 99,000 so'm\n\nTo'lov uchun admin bilan bog'laning: @trackzy_admin",
        "limit_reached": "⚠️ Kunlik limitingiz tugadi ({limit} ta).\n\n💎 <b>Premium</b> oling — cheksiz foydalaning!\n/premium",
        "processing": "⏳ Tekshirilmoqda...",
        "not_found": "❌ Ma'lumot topilmadi. Boshqa link yoki audio yuboring.",
        "language_choose": "🌍 Tilni tanlang:",
        "lang_set": "✅ Til o'zgartirildi!",
        "admin_stats": "📊 <b>Statistika</b>\n\nJami foydalanuvchilar: {total}\nPremium: {premium}",
        "subscribe_required": "📢 Botdan foydalanish uchun kanalga obuna bo'ling:\n{channel}\n\nObuna bo'lgach /start bosing.",
    },
    "ru": {
        "welcome": "🎵 Добро пожаловать в <b>Trackzy</b>!\n\nЯ помогу вам:\n• 🔗 Отправьте ссылку → инфо о видео/музыке\n• 🎤 Аудио/голосовое → название музыки\n• 📱 YouTube, TikTok, Instagram, Facebook\n\n/help — помощь\n/premium — подписка\n/language — язык",
        "help": "📖 <b>Помощь</b>\n\n🔗 <b>Отправка ссылки:</b>\nОтправьте ссылку YouTube, TikTok, Instagram, Facebook\n\n🎵 <b>Распознавание музыки:</b>\nОтправьте голосовое сообщение или аудио файл\n\n💎 <b>Premium:</b>\nНеограниченные запросы + быстрый ответ\n\n📊 <b>Бесплатный лимит:</b>\n{limit} запросов в день",
        "premium_info": "💎 <b>Premium подписка</b>\n\n✅ Неограниченные запросы\n✅ Быстрый ответ\n✅ Без рекламы\n\n💰 <b>Цена:</b>\n• 1 месяц — 15,000 сум\n• 3 месяца — 35,000 сум\n• 1 год — 99,000 сум\n\nДля оплаты: @trackzy_admin",
        "limit_reached": "⚠️ Дневной лимит исчерпан ({limit} запросов).\n\n💎 Оформите <b>Premium</b> — пользуйтесь без ограничений!\n/premium",
        "processing": "⏳ Обрабатывается...",
        "not_found": "❌ Информация не найдена. Отправьте другую ссылку или аудио.",
        "language_choose": "🌍 Выберите язык:",
        "lang_set": "✅ Язык изменён!",
        "admin_stats": "📊 <b>Статистика</b>\n\nВсего пользователей: {total}\nPremium: {premium}",
        "subscribe_required": "📢 Для использования бота подпишитесь на канал:\n{channel}\n\nПосле подписки нажмите /start.",
    },
    "en": {
        "welcome": "🎵 Welcome to <b>Trackzy</b>!\n\nI can help you:\n• 🔗 Send a link → video/music info\n• 🎤 Audio/voice message → song name\n• 📱 YouTube, TikTok, Instagram, Facebook\n\n/help — help\n/premium — subscription\n/language — language",
        "help": "📖 <b>Help</b>\n\n🔗 <b>Send a link:</b>\nSend YouTube, TikTok, Instagram, Facebook link\n\n🎵 <b>Music recognition:</b>\nSend a voice message or audio file\n\n💎 <b>Premium:</b>\nUnlimited requests + fast response\n\n📊 <b>Free limit:</b>\n{limit} requests per day",
        "premium_info": "💎 <b>Premium subscription</b>\n\n✅ Unlimited requests\n✅ Fast response\n✅ No ads\n\n💰 <b>Price:</b>\n• 1 month — 15,000 UZS\n• 3 months — 35,000 UZS\n• 1 year — 99,000 UZS\n\nContact for payment: @trackzy_admin",
        "limit_reached": "⚠️ Daily limit reached ({limit} requests).\n\n💎 Get <b>Premium</b> — unlimited access!\n/premium",
        "processing": "⏳ Processing...",
        "not_found": "❌ Info not found. Send another link or audio.",
        "language_choose": "🌍 Choose language:",
        "lang_set": "✅ Language changed!",
        "admin_stats": "📊 <b>Stats</b>\n\nTotal users: {total}\nPremium: {premium}",
        "subscribe_required": "📢 Subscribe to our channel to use the bot:\n{channel}\n\nThen press /start.",
    }
}

def t(user_id, key, **kwargs):
    lang = get_language(user_id)
    text = TEXTS.get(lang, TEXTS["uz"]).get(key, "")
    return text.format(**kwargs) if kwargs else text

# ==================== BOT SETUP ====================
bot = Bot(token=BOT_TOKEN, parse_mode="HTML")
dp = Dispatcher(storage=MemoryStorage())

# ==================== KEYBOARDS ====================
def lang_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 O'zbek", callback_data="lang_uz"),
            InlineKeyboardButton(text="🇺🇿 Lotin", callback_data="lang_uz_lat"),
        ],
        [
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en"),
        ]
    ])

def main_keyboard(user_id):
    lang = get_language(user_id)
    labels = {
        "uz": ["💎 Premium", "📖 Yordam", "🌍 Til", "📊 Statistika"],
        "uz_lat": ["💎 Premium", "📖 Yordam", "🌍 Til", "📊 Statistika"],
        "ru": ["💎 Premium", "📖 Помощь", "🌍 Язык", "📊 Статистика"],
        "en": ["💎 Premium", "📖 Help", "🌍 Language", "📊 Stats"],
    }
    lb = labels.get(lang, labels["uz"])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=lb[0], callback_data="premium"),
         InlineKeyboardButton(text=lb[1], callback_data="help")],
        [InlineKeyboardButton(text=lb[2], callback_data="language"),
         InlineKeyboardButton(text=lb[3], callback_data="mystats")],
    ])

# ==================== LINK PARSER ====================
SUPPORTED_DOMAINS = [
    "youtube.com", "youtu.be",
    "tiktok.com",
    "instagram.com",
    "facebook.com", "fb.watch",
    "twitter.com", "x.com",
    "vk.com",
    "soundcloud.com",
    "spotify.com",
]

def is_supported_link(text):
    return any(domain in text.lower() for domain in SUPPORTED_DOMAINS)

async def get_video_info(url):
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'extract_flat': False,
        'skip_download': True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return info
    except Exception as e:
        return None

def format_duration(seconds):
    if not seconds:
        return "N/A"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"

def format_number(n):
    if not n:
        return "N/A"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)

def format_info(info, lang="uz"):
    title = info.get("title", "N/A")
    uploader = info.get("uploader", info.get("channel", "N/A"))
    duration = format_duration(info.get("duration"))
    views = format_number(info.get("view_count"))
    likes = format_number(info.get("like_count"))
    upload_date = info.get("upload_date", "")
    if upload_date and len(upload_date) == 8:
        upload_date = f"{upload_date[6:8]}.{upload_date[4:6]}.{upload_date[:4]}"
    description = info.get("description", "")[:200] if info.get("description") else ""
    webpage_url = info.get("webpage_url", "")
    extractor = info.get("extractor_key", "").upper()

    if lang in ["uz", "uz_lat"]:
        text = f"""🎬 <b>{title}</b>

👤 Kanal/Ijrochi: <b>{uploader}</b>
⏱ Davomiyligi: <b>{duration}</b>
👁 Ko'rishlar: <b>{views}</b>
❤️ Layklar: <b>{likes}</b>
📅 Sana: <b>{upload_date}</b>
📱 Platforma: <b>{extractor}</b>"""
    elif lang == "ru":
        text = f"""🎬 <b>{title}</b>

👤 Канал/Исполнитель: <b>{uploader}</b>
⏱ Длительность: <b>{duration}</b>
👁 Просмотры: <b>{views}</b>
❤️ Лайки: <b>{likes}</b>
📅 Дата: <b>{upload_date}</b>
📱 Платформа: <b>{extractor}</b>"""
    else:
        text = f"""🎬 <b>{title}</b>

👤 Channel/Artist: <b>{uploader}</b>
⏱ Duration: <b>{duration}</b>
👁 Views: <b>{views}</b>
❤️ Likes: <b>{likes}</b>
📅 Date: <b>{upload_date}</b>
📱 Platform: <b>{extractor}</b>"""

    if description:
        text += f"\n\n📝 {description}..."
    if webpage_url:
        text += f"\n\n🔗 <a href='{webpage_url}'>Link</a>"
    return text

# ==================== SHAZAM ====================
async def recognize_audio(file_path):
    try:
        shazam = Shazam()
        out = await shazam.recognize(file_path)
        if out and "track" in out:
            track = out["track"]
            title = track.get("title", "N/A")
            subtitle = track.get("subtitle", "N/A")
            genre = track.get("genres", {}).get("primary", "N/A")
            return title, subtitle, genre
    except Exception as e:
        pass
    return None, None, None

def format_shazam(title, artist, genre, lang="uz"):
    if lang in ["uz", "uz_lat"]:
        return f"""🎵 <b>Musiqa topildi!</b>

🎼 Nomi: <b>{title}</b>
🎤 Ijrochi: <b>{artist}</b>
🎸 Janr: <b>{genre}</b>"""
    elif lang == "ru":
        return f"""🎵 <b>Музыка найдена!</b>

🎼 Название: <b>{title}</b>
🎤 Исполнитель: <b>{artist}</b>
🎸 Жанр: <b>{genre}</b>"""
    else:
        return f"""🎵 <b>Music found!</b>

🎼 Title: <b>{title}</b>
🎤 Artist: <b>{artist}</b>
🎸 Genre: <b>{genre}</b>"""

# ==================== HANDLERS ====================
@dp.message(CommandStart())
async def start_handler(message: types.Message):
    user = message.from_user
    add_user(user.id, user.username, user.full_name)
    await message.answer(
        t(user.id, "welcome"),
        reply_markup=main_keyboard(user.id)
    )

@dp.message(Command("help"))
async def help_handler(message: types.Message):
    await message.answer(t(message.from_user.id, "help", limit=DAILY_FREE_LIMIT))

@dp.message(Command("premium"))
async def premium_handler(message: types.Message):
    await message.answer(t(message.from_user.id, "premium_info"))

@dp.message(Command("language"))
async def language_handler(message: types.Message):
    await message.answer(t(message.from_user.id, "language_choose"), reply_markup=lang_keyboard())

@dp.message(Command("stats"))
async def admin_stats(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    total, premium = get_stats()
    await message.answer(t(message.from_user.id, "admin_stats", total=total, premium=premium))

@dp.message(Command("setpremium"))
async def set_premium_cmd(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("Foydalanish: /setpremium USER_ID [kunlar]")
        return
    try:
        uid = int(args[1])
        days = int(args[2]) if len(args) > 2 else 30
        set_premium(uid, days)
        await message.answer(f"✅ {uid} ga {days} kunlik premium berildi!")
        await bot.send_message(uid, "💎 Sizga Premium berildi! Cheksiz foydalaning.")
    except Exception as e:
        await message.answer(f"Xato: {e}")

# Callback handlers
@dp.callback_query(F.data.startswith("lang_"))
async def lang_callback(callback: CallbackQuery):
    lang = callback.data.replace("lang_", "")
    set_language(callback.from_user.id, lang)
    await callback.message.edit_text(t(callback.from_user.id, "lang_set"))
    await callback.answer()

@dp.callback_query(F.data == "premium")
async def premium_callback(callback: CallbackQuery):
    await callback.message.answer(t(callback.from_user.id, "premium_info"))
    await callback.answer()

@dp.callback_query(F.data == "help")
async def help_callback(callback: CallbackQuery):
    await callback.message.answer(t(callback.from_user.id, "help", limit=DAILY_FREE_LIMIT))
    await callback.answer()

@dp.callback_query(F.data == "language")
async def language_callback(callback: CallbackQuery):
    await callback.message.answer(t(callback.from_user.id, "language_choose"), reply_markup=lang_keyboard())
    await callback.answer()

@dp.callback_query(F.data == "mystats")
async def mystats_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    lang = get_language(uid)
    premium_status = "✅ Premium" if is_premium(uid) else "❌ Tekin"
    conn = sqlite3.connect("trackzy.db")
    c = conn.cursor()
    c.execute("SELECT daily_count FROM users WHERE user_id=?", (uid,))
    row = c.fetchone()
    conn.close()
    count = row[0] if row else 0
    text = f"👤 ID: <code>{uid}</code>\n💎 Status: {premium_status}\n📊 Bugungi so'rovlar: {count}/{DAILY_FREE_LIMIT}"
    await callback.message.answer(text)
    await callback.answer()

# Text/link handler
@dp.message(F.text)
async def text_handler(message: types.Message):
    uid = message.from_user.id
    text = message.text.strip()

    if not is_supported_link(text):
        await message.answer("🔗 Iltimos, YouTube, TikTok, Instagram, Facebook yoki boshqa platforma linkini yuboring.")
        return

    if not check_limit(uid):
        await message.answer(t(uid, "limit_reached", limit=DAILY_FREE_LIMIT))
        return

    msg = await message.answer(t(uid, "processing"))
    info = await get_video_info(text)

    if not info:
        await msg.edit_text(t(uid, "not_found"))
        return

    lang = get_language(uid)
    result = format_info(info, lang)
    increment_count(uid)

    # Premium bo'lmasa reklama qo'sh
    if not is_premium(uid):
        result += f"\n\n📢 <i>💎 Premium oling — reklamasiz va cheksiz!</i>\n/premium"

    await msg.edit_text(result, disable_web_page_preview=False)

# Audio/voice handler
@dp.message(F.voice | F.audio)
async def audio_handler(message: types.Message):
    uid = message.from_user.id

    if not check_limit(uid):
        await message.answer(t(uid, "limit_reached", limit=DAILY_FREE_LIMIT))
        return

    msg = await message.answer(t(uid, "processing"))

    try:
        if message.voice:
            file = await bot.get_file(message.voice.file_id)
        else:
            file = await bot.get_file(message.audio.file_id)

        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
            tmp_path = tmp.name

        await bot.download_file(file.file_path, tmp_path)
        title, artist, genre = await recognize_audio(tmp_path)
        os.unlink(tmp_path)

        if title:
            lang = get_language(uid)
            result = format_shazam(title, artist, genre, lang)
            increment_count(uid)
            if not is_premium(uid):
                result += f"\n\n📢 <i>💎 Premium oling — reklamasiz va cheksiz!</i>\n/premium"
            await msg.edit_text(result)
        else:
            await msg.edit_text(t(uid, "not_found"))
    except Exception as e:
        await msg.edit_text(t(uid, "not_found"))

# ==================== MAIN ====================
async def main():
    init_db()
    print("🚀 Trackzy bot ishga tushdi!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

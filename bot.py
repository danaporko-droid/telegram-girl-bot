import asyncio
import aiosqlite
import os
import random
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from PIL import Image, ImageFilter

# Настройки через переменные окружения (Render / Railway)
BOT_TOKEN = os.getenv("BOT_TOKEN")
CHANNEL_ID = int(os.getenv("CHANNEL_ID", "-1001234567890"))
CHANNEL_USERNAME = os.getenv("CHANNEL_USERNAME", "your_channel")
REQUIRED_REFERRALS = int(os.getenv("REQUIRED_REFERRALS", "10"))
PHOTO_PATH = "photos/girl.jpg"

if not BOT_TOKEN:
    raise ValueError("Укажи BOT_TOKEN в переменных окружения")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

async def init_db():
    async with aiosqlite.connect("users.db") as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                referrals INTEGER DEFAULT 0,
                referred_by INTEGER,
                photo_unlocked INTEGER DEFAULT 0
            )
        """)
        await db.commit()

async def get_user(user_id: int):
    async with aiosqlite.connect("users.db") as db:
        async with db.execute(
            "SELECT referrals, referred_by, photo_unlocked FROM users WHERE user_id = ?",
            (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return {"referrals": row[0], "referred_by": row[1], "photo_unlocked": row[2]}
            return None

async def create_user(user_id: int, referred_by: int = None):
    async with aiosqlite.connect("users.db") as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, referred_by) VALUES (?, ?)",
            (user_id, referred_by)
        )
        await db.commit()

async def add_referral(referrer_id: int):
    async with aiosqlite.connect("users.db") as db:
        await db.execute(
            "UPDATE users SET referrals = referrals + 1 WHERE user_id = ?",
            (referrer_id,)
        )
        await db.commit()

class Chat(StatesGroup):
    talking = State()

async def is_subscribed(user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return False

def make_blur(input_path: str, output_path: str):
    img = Image.open(input_path)
    blurred = img.filter(ImageFilter.GaussianBlur(radius=30))
    blurred.save(output_path)

@dp.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    user_id = message.from_user.id
    args = command.args

    referred_by = None
    if args and args.startswith("ref"):
        try:
            referred_by = int(args[3:])
            if referred_by == user_id:
                referred_by = None
        except ValueError:
            referred_by = None

    user = await get_user(user_id)
    if not user:
        await create_user(user_id, referred_by)
        if referred_by:
            await add_referral(referred_by)
            try:
                await bot.send_message(referred_by, "✅ Кто-то перешёл по твоей ссылке! +1 реферал")
            except Exception:
                pass

    await message.answer(
        "📩 <b>Тебе написала девушка</b>\n\n"
        "Привет... увидела тебя в рекомендациях 😊\n"
        "Как дела?",
        parse_mode="HTML"
    )
    await state.set_state(Chat.talking)
    await state.update_data(msg_count=0)

@dp.message(Chat.talking)
async def chatting(message: Message, state: FSMContext):
    user_id = message.from_user.id

    if not await is_subscribed(user_id):
        await message.answer(
            f"Чтобы ответить ей, сначала подпишись на канал:\n"
            f"https://t.me/{CHANNEL_USERNAME}\n\n"
            "После подписки просто напиши любое сообщение."
        )
        return

    replies = [
        "Привет) ты симпатичный... откуда ты?",
        "Мне с тобой интересно общаться 🙈",
        "А ты сейчас один?",
        "Хочешь, я тебе кое-что покажу? 😏",
        "Ты такой милый в переписке...",
        "Мне кажется, мы хорошо бы смотрелись вместе...",
    ]
    await message.answer(random.choice(replies))

    data = await state.get_data()
    count = data.get("msg_count", 0) + 1
    await state.update_data(msg_count=count)

    if count >= 4:
        user = await get_user(user_id)
        if user and not user["photo_unlocked"]:
            os.makedirs("photos", exist_ok=True)
            blur_path = "photos/blurred.jpg"
            if os.path.exists(PHOTO_PATH):
                make_blur(PHOTO_PATH, blur_path)
                me = await bot.me()
                await message.answer_photo(
                    FSInputFile(blur_path),
                    caption=(
                        "Она отправила тебе фото 🙈\n\n"
                        f"Чтобы увидеть его, пригласи {REQUIRED_REFERRALS} друзей.\n"
                        f"Твоя ссылка:\n"
                        f"https://t.me/{me.username}?start=ref{user_id}\n\n"
                        f"Приглашено: {user['referrals']}/{REQUIRED_REFERRALS}"
                    )
                )
            else:
                await message.answer("Фото пока не добавлено. Положи girl.jpg в папку photos/")
            await state.clear()

@dp.message()
async def check_unlock(message: Message):
    user_id = message.from_user.id
    user = await get_user(user_id)

    if user and user["referrals"] >= REQUIRED_REFERRALS and not user["photo_unlocked"]:
        async with aiosqlite.connect("users.db") as db:
            await db.execute(
                "UPDATE users SET photo_unlocked = 1 WHERE user_id = ?",
                (user_id,)
            )
            await db.commit()

        if os.path.exists(PHOTO_PATH):
            await message.answer_photo(
                FSInputFile(PHOTO_PATH),
                caption="Вот фото, которое она тебе отправила 🔥"
            )
        else:
            await message.answer("Фото ещё не загружено.")

async def main():
    await init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

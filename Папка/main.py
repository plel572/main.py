"""
Telegram бот для шифрования/расшифровки текста с помощью двузначного ключа (шифр Цезаря)
Реализован на aiogram 3.x с хранением данных в JSON, админ-панелью и логированием.
"""

from zoneinfo import ZoneInfo
import datetime
import asyncio
import logging
import os
import json
import time
from typing import Dict, Any, Optional, Union

from aiogram import Dispatcher
from aiogram.client.telegram import TelegramAPIServer
from aiogram.exceptions import TelegramNetworkError
from aiogram.client.session.aiohttp import AiohttpSession
from datetime import datetime
from aiogram.types import FSInputFile
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton,
    Message, CallbackQuery
)
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest

# ===================== Конфигурация =====================
BOT_TOKEN = "7994964950:AAGjjbjRxbeK_UixHRXwkzC8UimSEIk7TFI"  # Замените на токен вашего бота
ADMIN_CODE = "3698741"           # Секретный код для доступа к админ-панели
ADMIN_ID = 7765759606             # ID администратора для уведомлений (замените на реальный)
MAX_LEN_REGULAR = 300            # Максимальное количество символов без вип
MAX_LEN_VIP = 1300               # Максимальное количество символов с вип
ENABLE_AUTO_SHUTDOWN = True          # Включить/выключить автоотключение
SHUTDOWN_TIME = 18                    # Час выключения (18:00)
SHUTDOWN_TIMEZONE = "Etc/GMT-7"    # GMT+7 (можно заменить на свой, например "Asia/Novosibirsk")
ONLINE_NOTIFICATION_TEXT = "✅ Бот снова в сети! Приятного использования."

# Пути к файлам
DATA_DIR = "data"
USERS_FILE = os.path.join(DATA_DIR, "users.json")
STATUS_FILE = os.path.join(DATA_DIR, "bot_status.json")
ERROR_LOG = os.path.join(DATA_DIR, "errors.log")

# Пути к картинкам
INSTRUCTION_IMAGE_PATH = "data/image/instruction.jpg"  # инструкция
ENCRYPTION_IMAGE_PATH = "data/image/encrypt.jpg"       # зашифровка

# Русский алфавит (33 буквы, включая 'ё')
RUSSIAN_ALPHABET = 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя'
ALPHABET_LENGTH = len(RUSSIAN_ALPHABET)

# ===================== Настройка логирования =====================
os.makedirs(DATA_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(ERROR_LOG, encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ===================== Менеджер файлов =====================
class FileManager:
    """Класс для работы с JSON файлами"""
    
    @staticmethod
    def read_json(file_path: str, default: Any = None) -> Any:
        """Чтение JSON из файла, если файл не существует возвращает default"""
        if not os.path.exists(file_path):
            return default
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Ошибка чтения {file_path}: {e}")
            return default
    
    @staticmethod
    def write_json(file_path: str, data: Any) -> bool:
        """Запись JSON в файл"""
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            logger.error(f"Ошибка записи {file_path}: {e}")
            return False

# ===================== Инициализация файлов при старте =====================
def init_data_files():
    """Создаёт файлы данных с начальными значениями, если их нет"""
    # users.json
    users = FileManager.read_json(USERS_FILE, {})
    if not users:
        FileManager.write_json(USERS_FILE, {})
    
    # bot_status.json
    status = FileManager.read_json(STATUS_FILE, {})
    if not status:
        FileManager.write_json(STATUS_FILE, {"status": "online", "offline_message": ""})

def init_admin_user():
    if ADMIN_ID:
        users = FileManager.read_json(USERS_FILE, {})
        admin_id_str = str(ADMIN_ID)
        if admin_id_str not in users:
            users[admin_id_str] = {
                "name": "Admin",
                "reg_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_blocked": False,
                "is_moderator": True,
                "is_vip": True
            }
            FileManager.write_json(USERS_FILE, users)
        else:
            # Если запись уже есть, но нет прав модератора — добавляем
            if not users[admin_id_str].get("is_moderator", False):
                users[admin_id_str]["is_moderator"] = True
                FileManager.write_json(USERS_FILE, users)

            if not users[admin_id_str].get("is_vip", False):
                users[admin_id_str]["is_vip"] = True
                FileManager.write_json(USERS_FILE, users)

init_data_files()
init_admin_user()

# ===================== Клавиатуры =====================
def main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Главное меню для обычных пользователей"""
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="🔒 Зашифровать"),
        KeyboardButton(text="🔓 Расшифровать")
    )
    builder.row(
        KeyboardButton(text="📖 Инструкция"),
        KeyboardButton(text="👤 Мой профиль")
    )
    return builder.as_markup(resize_keyboard=True)

def admin_menu_keyboard() -> ReplyKeyboardMarkup:
    """Меню для администратора"""
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="📢 Рассылка всем"),
        KeyboardButton(text="✉️ Сообщение пользователю")
    )
    builder.row(
        KeyboardButton(text="⏰ Выключить бота через 5 мин"),
        KeyboardButton(text="🚫 Заблокировать пользователя")
    )
    builder.row(
        KeyboardButton(text="✅ Разблокировать пользователя"),
        KeyboardButton(text="👑 Выдать VIP")
    )
    builder.row(
        KeyboardButton(text="🏠 Обратно в меню")
    )
    return builder.as_markup(resize_keyboard=True)

def back_to_menu_inline() -> InlineKeyboardMarkup:
    """Инлайн-кнопка для возврата в меню"""
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text="🔙 Обратно в меню", callback_data="back_to_menu"))
    return builder.as_markup()

# ===================== Middleware для проверки блокировки =====================
class BlockCheckMiddleware:
    """Middleware проверяет, не заблокирован ли пользователь"""
    async def __call__(self, handler, event: Message, data: Dict[str, Any]):
        user_id = event.from_user.id
        users = FileManager.read_json(USERS_FILE, {})
        user_data = users.get(str(user_id))
        
        # Если пользователь заблокирован, блокируем все действия кроме /start
        if user_data and user_data.get("is_blocked", False):
            # Проверяем, не команда ли /start (чтобы можно было начать диалог)
            if event.text and event.text.startswith("/start"):
                return await handler(event, data)
            else:
                await event.answer("⛔ Вы заблокированы и не можете использовать бота.")
                return
        return await handler(event, data)

# ===================== FSM Состояния =====================
class Form(StatesGroup):
    """Состояния для различных сценариев"""
    # Шифрование/расшифровка
    waiting_for_name = State()
    waiting_for_encrypt = State()
    waiting_for_decrypt = State()
    # Админка
    waiting_for_admin_code = State()
    waiting_for_broadcast_text = State()
    waiting_for_user_id = State()
    waiting_for_message_text = State()
    waiting_for_block_user = State()
    waiting_for_unblock_user = State()
    waiting_for_vip_user = State()

# ===================== Функции шифрования =====================
def caesar_cipher(text: str, key: int, decrypt: bool = False) -> str:
    """
    Шифр Цезаря для русского текста.
    :param text: исходный текст
    :param key: ключ сдвига (0-99)
    :param decrypt: если True, то расшифровка (сдвиг в обратную сторону)
    :return: преобразованный текст
    """
    if decrypt:
        key = -key
    result = []
    for char in text:
        lower_char = char.lower()
        if lower_char in RUSSIAN_ALPHABET:
            idx = RUSSIAN_ALPHABET.index(lower_char)
            new_idx = (idx + key) % ALPHABET_LENGTH
            new_char = RUSSIAN_ALPHABET[new_idx]
            # Сохраняем оригинальный регистр
            if char.isupper():
                new_char = new_char.upper()
            result.append(new_char)
        else:
            # Небуквенные символы оставляем без изменений
            result.append(char)
    return ''.join(result)

def parse_encrypt_input(text: str, is_vip: bool = False) -> tuple[Optional[str], Optional[int]]:
    parts = text.rsplit('|', 1)
    if len(parts) != 2:
        return None, None
    text_part = parts[0].strip()
    key_part = parts[1].strip()
    
    if not text_part or not key_part:
        return None, None
    
    try:
        key = int(key_part)
        if key < 10 or key > 99:
            return None, None
    except ValueError:
        return None, None
    
    max_len = MAX_LEN_VIP if is_vip else MAX_LEN_REGULAR
    if len(text_part) > max_len:
        return None, None
    
    return text_part, key

# ===================== Утилиты =====================
def get_time_greeting(name: str) -> str:
    """Возвращает приветствие в зависимости от времени суток"""
    hour = datetime.now().hour
    if 4 <= hour < 11:
        greeting = "Доброе утро"
    elif 11 <= hour < 17:
        greeting = "Добрый день"
    elif 17 <= hour < 23:
        greeting = "Добрый вечер"
    else:
        greeting = "Доброй ночи"
    return f"{greeting}, {name}!"

async def send_to_admin(bot: Bot, message: str):
    """Отправляет сообщение администратору (если известен ADMIN_ID)"""
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, message)
        except Exception as e:
            logger.error(f"Не удалось отправить сообщение админу: {e}")

async def notify_all_users_bot_online():
    """Фоновая задача: отправляет уведомление о запуске всем пользователям (кроме заблокированных)"""
    users = FileManager.read_json(USERS_FILE, {})
    sent = 0
    failed = 0
    for uid, user_data in users.items():
        if user_data.get("is_blocked", False):
            continue
        try:
            await bot.send_message(int(uid), ONLINE_NOTIFICATION_TEXT)
            sent += 1
            await asyncio.sleep(0.05)  # небольшая задержка, чтобы не превысить лимиты Telegram
        except Exception as e:
            logger.error(f"Не удалось отправить уведомление пользователю {uid}: {e}")
            failed += 1
    logger.info(f"Рассылка уведомления о запуске завершена: отправлено {sent}, ошибок {failed}")

# ===================== Инициализация бота и диспетчера =====================
session = AiohttpSession(timeout=120)  # 60 секунд
bot = Bot(token=BOT_TOKEN, session=session, parse_mode='HTML')
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# Регистрируем middleware
dp.message.middleware()

# ===================== Хэндлеры =====================

# ---------- Команда /start ----------
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    
    if user_id not in users:
        # Новый пользователь
        await state.set_state(Form.waiting_for_name)
        await message.answer(
            "👋 Привет! Я бот для шифрования и расшифровки текста.\n"
            "Давайте познакомимся. Как вас зовут? (введите имя c ЗАГЛАВНОЙ буквы)"
        )
        # Сохраним в state, что ожидаем имя
        await state.update_data(waiting_for_name=True)
    else:
        # Существующий пользователь
        name = users[user_id]["name"]
        greeting = get_time_greeting(name)
        await message.answer(greeting, reply_markup=main_menu_keyboard())
        await state.clear()

# Обработчик ввода имени
@dp.message(StateFilter(Form.waiting_for_name))
async def process_name_input(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("waiting_for_name"):
        name = message.text.strip()
        if not name:
            await message.answer("Имя не может быть пустым. Введите имя:")
            return
        
        user_id = str(message.from_user.id)
        users = FileManager.read_json(USERS_FILE, {})
        users[user_id] = {
            "name": name,
            "reg_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "is_blocked": False,
            "is_moderator": False,
            "is_vip": False
        }
        FileManager.write_json(USERS_FILE, users)
        
        await message.answer(
            f"Приятно познакомиться, {name}!\n"
            "Теперь вы можете пользоваться ботом.",
            reply_markup=main_menu_keyboard()
        )
        await state.clear()
    else:
        # Если не ожидаем имя, просто игнорируем или перенаправляем в меню
        await state.clear()
        await message.answer("Используйте кнопки меню.", reply_markup=main_menu_keyboard())

# ---------- Обработка кнопки "Обратно в меню" (реплай) ----------
@dp.message(F.text == "🏠 Обратно в меню")
async def back_to_menu_reply(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Главное меню:", reply_markup=main_menu_keyboard())

# ---------- Инлайн кнопка "Обратно в меню" ----------
@dp.callback_query(F.data == "back_to_menu")
async def back_to_menu_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer("Главное меню:", reply_markup=main_menu_keyboard())
    await callback.answer()

# ---------- Кнопка "Инструкция" ----------
@dp.message(F.text == "📖 Инструкция")
async def instruction(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "📚 <b>Инструкция по использованию</b>\n\n"
        "🔒 <b>Зашифровать:</b> отправьте текст и двузначный код в формате:\n"
        "<code>Текст | 12</code>\n"
        "Где 12 — ключ шифрования (число от 10 до 99).\n\n"
        "🔓 <b>Расшифровать:</b> аналогично, введите зашифрованный текст и тот же ключ.\n\n"
        "👤 <b>Мой профиль:</b> информация о вас.\n\n"
        "⏰ Бот автоматически определяет время суток для приветствия.\n\n"
        "Служба поддрежки (главный модератор): @plel_572"
    )
    
    if os.path.exists(INSTRUCTION_IMAGE_PATH):
        photo = FSInputFile(INSTRUCTION_IMAGE_PATH)
        await message.answer_photo(
            photo=photo,
            caption=text,
            reply_markup=main_menu_keyboard()
        )
    else:
        # Если файл не найден, отправляем только текст
        await message.answer(text, reply_markup=main_menu_keyboard())

# ---------- Кнопка "Мой профиль" ----------
@dp.message(F.text == "👤 Мой профиль")
async def my_profile(message: Message, state: FSMContext):
    await state.clear()
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    user_info = users.get(user_id)
    if user_info:
        vip_status = "✅ VIP" if user_info.get("is_vip", False) else "❌ обычный"
        text = (
        f"👤 <b>Ваш профиль</b>\n"
        f"Имя: {user_info['name']}\n"
        f"Дата регистрации: {user_info['reg_date']}\n"
        f"Статус: {'✅ активен' if not user_info.get('is_blocked', False) else '⛔ заблокирован'}\n"
        f"Модератор: {'✅ да' if user_info.get('is_moderator', False) else '❌ нет'}\n"
        f"VIP: {vip_status}"
    )
    else:
        text = "Профиль не найден. Напишите /start для регистрации."
    await message.answer(text, reply_markup=main_menu_keyboard())

# ---------- Кнопка "Зашифровать" ----------
@dp.message(F.text == "🔒 Зашифровать")
async def encrypt_start(message: Message, state: FSMContext):
    await state.set_state(Form.waiting_for_encrypt)
    text = (
        "🔐 Отправьте текст, который нужно зашифровать, и ключ в формате:\n"
        "<code>Текст | 12</code>\n"
        "Ключ — двузначное число (10-99). Максимальная длина текста 300 символов."
    )
    
    if os.path.exists(ENCRYPTION_IMAGE_PATH):
        photo = FSInputFile(ENCRYPTION_IMAGE_PATH)
        # Пытаемся отправить фото до 3 раз с задержкой
        for attempt in range(3):
            try:
                await message.answer_photo(
                    photo=photo,
                    caption=text,
                    reply_markup=back_to_menu_inline()
                )
                return  # Успешно – выходим
            except TelegramNetworkError as e:
                logger.warning(f"Попытка {attempt+1}/3 не удалась: {e}")
                if attempt == 2:  # Последняя попытка
                    raise  # Пробрасываем исключение для общего обработчика
                await asyncio.sleep(2 ** attempt)  # Экспоненциальная задержка: 1, 2, 4... сек
    else:
        await message.answer(text, reply_markup=back_to_menu_inline())

# Обработчик ввода для шифрования
@dp.message(Form.waiting_for_encrypt)
async def process_encrypt(message: Message, state: FSMContext):
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    user_data = users.get(user_id, {})
    is_vip = user_data.get("is_vip", False)
    
    text, key = parse_encrypt_input(message.text, is_vip)
    if text is None or key is None:
        max_len = MAX_LEN_VIP if is_vip else MAX_LEN_REGULAR
        await message.answer(
            f"❌ Неверный формат или превышена длина (макс. {max_len} символов).\n"
            "Пожалуйста, используйте:\n"
            "<code>Текст | 12</code>",
            reply_markup=back_to_menu_inline()
        )
        return
    
    encrypted = caesar_cipher(text, key, decrypt=False)
    await message.answer(
        f"✅ <b>Зашифрованный текст:</b>\n<code>{encrypted}</code>",
        reply_markup=back_to_menu_inline()
    )
    await state.clear()

# ---------- Кнопка "Расшифровать" ----------
@dp.message(F.text == "🔓 Расшифровать")
async def decrypt_start(message: Message, state: FSMContext):
    await state.set_state(Form.waiting_for_decrypt)
    await message.answer(
        "🔓 Отправьте зашифрованный текст и ключ в формате:\n"
        "<code>Текст | 12</code>\n"
        "Ключ должен совпадать с использованным при шифровании.",
        reply_markup=back_to_menu_inline()
    )

@dp.message(Form.waiting_for_decrypt)
async def process_decrypt(message: Message, state: FSMContext):
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    user_data = users.get(user_id, {})
    is_vip = user_data.get("is_vip", False)
    
    text, key = parse_encrypt_input(message.text, is_vip)
    if text is None or key is None:
        max_len = MAX_LEN_VIP if is_vip else MAX_LEN_REGULAR
        await message.answer(
            f"❌ Неверный формат или превышена длина (макс. {max_len} символов).\n"
            "Пожалуйста, используйте:\n"
            "<code>Текст | 12</code>",
            reply_markup=back_to_menu_inline()
        )
        return
    
    decrypted = caesar_cipher(text, key, decrypt=True)
    await message.answer(
        f"✅ <b>Расшифрованный текст:</b>\n<code>{decrypted}</code>",
        reply_markup=back_to_menu_inline()
    )
    await state.clear()

# ---------- Команда /moderation ----------
@dp.message(Command("moderation"))
async def moderation_start(message: Message, state: FSMContext):
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    user_data = users.get(user_id, {})
    
    # Проверяем, является ли пользователь модератором
    if user_data.get("is_moderator", False):
        # Уже модератор - сразу показываем админ-панель
        await message.answer(
            "✅ Добро пожаловать в админ-панель!",
            reply_markup=admin_menu_keyboard()
        )
    else:
        # Запрашиваем код
        await state.set_state(Form.waiting_for_admin_code)
        await message.answer("🔐 Введите секретный код для доступа к панели администратора:")

@dp.message(Form.waiting_for_admin_code)
async def process_admin_code(message: Message, state: FSMContext):
    if message.text == ADMIN_CODE:
        # Код верный - делаем пользователя модератором
        user_id = str(message.from_user.id)
        users = FileManager.read_json(USERS_FILE, {})
        if user_id not in users:
            # На случай, если пользователь каким-то образом не зарегистрирован
            users[user_id] = {
                "name": message.from_user.full_name or "Unknown",
                "reg_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "is_blocked": False,
                "is_moderator": True
            }
        else:
            users[user_id]["is_moderator"] = True
        FileManager.write_json(USERS_FILE, users)
        
        await state.clear()
        await message.answer(
            "✅ Код верен. Теперь вы модератор!",
            reply_markup=admin_menu_keyboard()
        )
    else:
        await message.answer("❌ Неверный код. Попробуйте ещё раз или введите /moderation заново.")
        await state.clear()

# ---------- команда /reset ---------
@dp.message(Command("reset"))
async def cmd_reset(message: Message, state: FSMContext):
    """Сбрасывает состояние пользователя (FSM)"""
    await state.clear()
    await message.answer(
        "🔄 Состояние сброшено. Используйте /start для начала работы.",
        reply_markup=main_menu_keyboard()  # можно сразу показать меню
    )

# ---------- Админ-функции ----------

# Рассылка
@dp.message(F.text == "📢 Рассылка всем")
async def broadcast_start(message: Message, state: FSMContext):
    # Проверка прав
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    if not users.get(user_id, {}).get("is_moderator", False):
        await message.answer("⛔ У вас нет прав для выполнения этой команды.")
        return
    await state.set_state(Form.waiting_for_broadcast_text)
    await message.answer(
        "📢 Введите текст для рассылки всем пользователям:",
        reply_markup=back_to_menu_inline()
    )

@dp.message(Form.waiting_for_broadcast_text)
async def process_broadcast(message: Message, state: FSMContext):
    broadcast_text = message.text
    users = FileManager.read_json(USERS_FILE, {})
    sent_count = 0
    failed_count = 0
    
    await message.answer("⏳ Начинаю рассылку...")
    
    for uid, user_data in users.items():
        if user_data.get("is_blocked", False):
            continue  # Пропускаем заблокированных
        try:
            await bot.send_message(int(uid), f"📢 <b>Рассылка от администратора:</b>\n\n{broadcast_text}")
            sent_count += 1
            await asyncio.sleep(0.05)  # Небольшая задержка, чтобы не спамить
        except Exception as e:
            logger.error(f"Ошибка отправки пользователю {uid}: {e}")
            failed_count += 1
    
    await message.answer(
        f"✅ Рассылка завершена.\nОтправлено: {sent_count}\nОшибок: {failed_count}",
        reply_markup=admin_menu_keyboard()
    )
    await state.clear()

# Сообщение пользователю
@dp.message(F.text == "✉️ Сообщение пользователю")
async def user_message_start(message: Message, state: FSMContext):
    # Проверка прав
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    if not users.get(user_id, {}).get("is_moderator", False):
        await message.answer("⛔ У вас нет прав для выполнения этой команды.")
        return
    await state.set_state(Form.waiting_for_user_id)
    await message.answer(
        "✉️ Введите ID пользователя (число), которому хотите отправить сообщение:",
        reply_markup=back_to_menu_inline()
    )

@dp.message(Form.waiting_for_user_id)
async def process_user_id(message: Message, state: FSMContext):
    try:
        user_id = int(message.text.strip())
    except ValueError:
        await message.answer("❌ Некорректный ID. Введите число.")
        return
    
    users = FileManager.read_json(USERS_FILE, {})
    if str(user_id) not in users:
        await message.answer("❌ Пользователь с таким ID не найден в базе.")
        await state.clear()
        return
    
    await state.update_data(target_user_id=user_id)
    await state.set_state(Form.waiting_for_message_text)
    await message.answer("✉️ Введите текст сообщения:")

@dp.message(Form.waiting_for_message_text)
async def process_user_message(message: Message, state: FSMContext):
    data = await state.get_data()
    target_id = data.get("target_user_id")
    text = message.text
    
    try:
        await bot.send_message(target_id, f"✉️ <b>Сообщение от администратора:</b>\n\n{text}")
        await message.answer("✅ Сообщение отправлено.", reply_markup=admin_menu_keyboard())
    except Exception as e:
        logger.error(f"Ошибка отправки сообщения пользователю {target_id}: {e}")
        await message.answer("❌ Не удалось отправить сообщение. Возможно, пользователь заблокировал бота.")
    
    await state.clear()

# Выключение бота через 5 минут
@dp.message(F.text == "⏰ Выключить бота через 5 мин")
async def shutdown_bot(message: Message, state: FSMContext):
    # Проверка прав
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    if not users.get(user_id, {}).get("is_moderator", False):
        await message.answer("⛔ У вас нет прав для выполнения этой команды.")
        return
    await message.answer(
        "⏳ Бот будет остановлен через 5 минут. Чтобы отменить, нажмите кнопку ниже.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="❌ Отменить выключение", callback_data="cancel_shutdown")]]
        )
    )
    # Сохраняем задачу в data, чтобы можно было отменить
    task = asyncio.create_task(shutdown_after_delay(300, message.chat.id))
    await state.update_data(shutdown_task=task)

async def shutdown_after_delay(seconds: int, chat_id: int):
    await asyncio.sleep(seconds)
    # Меняем статус в файле
    FileManager.write_json(STATUS_FILE, {"status": "offline", "offline_message": "Бот остановлен администратором"})
    await bot.send_message(chat_id, "🛑 Бот останавливается...")
    # Останавливаем polling
    await dp.stop_polling()

@dp.callback_query(F.data == "cancel_shutdown")
async def cancel_shutdown(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    task = data.get("shutdown_task")
    if task:
        task.cancel()
        await state.update_data(shutdown_task=None)
        await callback.message.edit_text("✅ Выключение отменено.")
    else:
        await callback.answer("Нет активной задачи на выключение.")
    await callback.answer()

# Блокировка пользователя
@dp.message(F.text == "🚫 Заблокировать пользователя")
async def block_user_start(message: Message, state: FSMContext):
    # Проверка прав
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    if not users.get(user_id, {}).get("is_moderator", False):
        await message.answer("⛔ У вас нет прав для выполнения этой команды.")
        return
    await state.set_state(Form.waiting_for_block_user)
    await message.answer(
        "🚫 Введите ID пользователя, которого нужно заблокировать:",
        reply_markup=back_to_menu_inline()
    )

@dp.message(Form.waiting_for_block_user)
async def process_block_user(message: Message, state: FSMContext):
    try:
        user_id = str(int(message.text.strip()))
    except ValueError:
        await message.answer("❌ Некорректный ID. Введите число.")
        return
    
    users = FileManager.read_json(USERS_FILE, {})
    if user_id not in users:
        await message.answer("❌ Пользователь с таким ID не найден.")
        await state.clear()
        return
    
    if users[user_id].get("is_blocked", False):
        await message.answer("⚠️ Пользователь уже заблокирован.")
    else:
        users[user_id]["is_blocked"] = True
        FileManager.write_json(USERS_FILE, users)
        await message.answer(f"✅ Пользователь {user_id} заблокирован.")
    
    await state.clear()

# Разблокировка пользователя
@dp.message(F.text == "✅ Разблокировать пользователя")
async def unblock_user_start(message: Message, state: FSMContext):
    # Проверка прав
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    if not users.get(user_id, {}).get("is_moderator", False):
        await message.answer("⛔ У вас нет прав для выполнения этой команды.")
        return
    await state.set_state(Form.waiting_for_unblock_user)
    await message.answer(
        "✅ Введите ID пользователя, которого нужно разблокировать:",
        reply_markup=back_to_menu_inline()
    )

@dp.message(Form.waiting_for_unblock_user)
async def process_unblock_user(message: Message, state: FSMContext):
    try:
        user_id = str(int(message.text.strip()))
    except ValueError:
        await message.answer("❌ Некорректный ID. Введите число.")
        return
    
    users = FileManager.read_json(USERS_FILE, {})
    if user_id not in users:
        await message.answer("❌ Пользователь с таким ID не найден.")
        await state.clear()
        return
    
    if not users[user_id].get("is_blocked", False):
        await message.answer("⚠️ Пользователь не заблокирован.")
    else:
        users[user_id]["is_blocked"] = False
        FileManager.write_json(USERS_FILE, users)
        await message.answer(f"✅ Пользователь {user_id} разблокирован.")
    
    await state.clear()

# Выдать VIP
@dp.message(F.text == "👑 Выдать VIP")
async def give_vip_start(message: Message, state: FSMContext):
    # Проверка прав
    user_id = str(message.from_user.id)
    users = FileManager.read_json(USERS_FILE, {})
    if not users.get(user_id, {}).get("is_moderator", False):
        await message.answer("⛔ У вас нет прав для выполнения этой команды.")
        return
    await state.set_state(Form.waiting_for_vip_user)
    await message.answer("👑 Введите ID пользователя, которому хотите выдать VIP статус:", reply_markup=back_to_menu_inline())

@dp.message(Form.waiting_for_vip_user)
async def process_give_vip(message: Message, state: FSMContext):
    try:
        target_id = str(int(message.text.strip()))
    except ValueError:
        await message.answer("❌ Некорректный ID. Введите число.")
        return

    users = FileManager.read_json(USERS_FILE, {})
    if target_id not in users:
        await message.answer("❌ Пользователь с таким ID не найден.")
        await state.clear()
        return

    users[target_id]["is_vip"] = True
    FileManager.write_json(USERS_FILE, users)
    await message.answer(f"✅ Пользователь {target_id} теперь VIP! (макс. 1300 символов)", reply_markup=admin_menu_keyboard())
    await state.clear()

async def auto_shutdown_checker():
    """Фоновая задача: проверяет время и выключает бота в будни в 18:00"""
    if not ENABLE_AUTO_SHUTDOWN:
        return
    
    shutdown_today = False
    while True:
        try:
            now = datetime.now(ZoneInfo(SHUTDOWN_TIMEZONE))
            # Проверяем, будний ли день (пн=0, вс=6; будни 0-4)
            if now.weekday() < 5:  # пн-пт
                if now.hour >= SHUTDOWN_TIME and not shutdown_today:
                    logger.info(f"Автовыключение: будний день, время {now.hour}:{now.minute}")
                    await send_to_admin(bot, f"🕒 Автовыключение по расписанию в {now.strftime('%H:%M')}")
                    FileManager.write_json(STATUS_FILE, {"status": "offline", "offline_message": "Автовыключение по расписанию"})
                    await dp.stop_polling()
                    break
                elif now.hour < SHUTDOWN_TIME:
                    shutdown_today = False  # сбрасываем флаг на следующий день
            else:
                shutdown_today = False      # выходной – сбрасываем
        except Exception as e:
            logger.error(f"Ошибка в auto_shutdown_checker: {e}")
        await asyncio.sleep(60)  # проверка каждую минуту

# ---------- Обработка некорректных сообщений ----------
@dp.message()
async def handle_unknown(message: Message):
    """Ловит все сообщения, не обработанные выше, и просит использовать меню"""
    await message.answer(
        "Я не понимаю эту команду. Пожалуйста, воспользуйтесь кнопками меню.",
        reply_markup=main_menu_keyboard()
    )

# ===================== Проверка статуса при старте =====================
async def notify_admin_on_startup():
    """Проверяет bot_status.json и уведомляет админа, если бот был офлайн, а также запускает рассылку пользователям"""
    status_data = FileManager.read_json(STATUS_FILE, {})
    if status_data.get("status") == "offline":
        # Было выключение, уведомляем админа
        await send_to_admin(bot, "✅ Бот снова в сети.")
        # Запускаем фоновую рассылку всем пользователям
        asyncio.create_task(notify_all_users_bot_online())
        # Обновляем статус на online
        FileManager.write_json(STATUS_FILE, {"status": "online", "offline_message": ""})
    else:
        logger.info("Бот запущен, статус был online")

# ===================== Graceful Shutdown =====================
async def on_shutdown():
    """Действия при остановке бота"""
    FileManager.write_json(STATUS_FILE, {"status": "offline", "offline_message": "Бот остановлен"})
    logger.info("Бот остановлен, статус обновлён на offline")

# ===================== Ловля любых ошибок =====================
@dp.errors()
async def errors_handler(update: types.Update, exception: Exception):
    logger.error(f"Ошибка при обработке обновления {update}: {exception}")
    # Можно попытаться ответить пользователю, если есть message
    if update.message:
        await update.message.answer("⚠️ Произошла внутренняя ошибка. Попробуйте позже.")
    return True

# ===================== Запуск =====================
async def main():
    await notify_admin_on_startup()
    dp.shutdown.register(on_shutdown)
    
    # Запуск фоновой задачи автовыключения
    asyncio.create_task(auto_shutdown_checker())
    
    logger.info("Бот запущен и готов к работе")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
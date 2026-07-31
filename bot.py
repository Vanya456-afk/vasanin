import random
import sqlite3
import asyncio
import logging
import os
from datetime import datetime
from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.contrib.middlewares.logging import LoggingMiddleware
from aiogram.utils import executor

# ========== НАСТРОЙКА ЛОГГИРОВАНИЯ ==========
logging.basicConfig(level=logging.INFO)

# ========== КОНФИГ ==========
TOKEN = os.getenv("8703734725:AAFblPYCdPMtJcVx747KiQVZnBWZskwyBP8")  # Токен из переменных окружения Render
if not TOKEN:
    raise ValueError("BOT_TOKEN не найден! Добавь переменную окружения в Render.")

bot = Bot(token=TOKEN)
dp = Dispatcher(bot)
dp.middleware.setup(LoggingMiddleware())

# ========== БАЗА ДАННЫХ ==========
# Используем постоянную директорию для Render
DB_PATH = os.path.join(os.path.dirname(__file__), 'squad.db')

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()

# Создаём таблицы
cursor.execute('''
CREATE TABLE IF NOT EXISTS players (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    gold INTEGER DEFAULT 100,
    level INTEGER DEFAULT 1,
    exp INTEGER DEFAULT 0,
    last_daily TIMESTAMP
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS squad (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    unit_name TEXT,
    unit_level INTEGER DEFAULT 1,
    is_active BOOLEAN DEFAULT 1
)
''')

cursor.execute('''
CREATE TABLE IF NOT EXISTS battle_state (
    user_id INTEGER PRIMARY KEY,
    enemy_name TEXT,
    enemy_emoji TEXT,
    enemy_hp INTEGER,
    enemy_damage_min INTEGER,
    enemy_damage_max INTEGER,
    player_hp INTEGER,
    player_damage INTEGER,
    defending BOOLEAN DEFAULT 0
)
''')

conn.commit()

# ========== ДАННЫЕ О ЮНИТАХ ==========
UNITS = {
    "Фрэнк": {
        "emoji": "🦍",
        "hp": 120,
        "damage": (15, 25),
        "rarity": "Редкий",
        "special": "Оглушение (шанс 30%)"
    },
    "Драко": {
        "emoji": "🐉",
        "hp": 100,
        "damage": (20, 35),
        "rarity": "Эпический",
        "special": "Огненное дыхание (+10 урона)"
    },
    "П.Е.К.К.А": {
        "emoji": "🤖",
        "hp": 150,
        "damage": (10, 20),
        "rarity": "Редкий",
        "special": "Щит (блокирует 50% урона)"
    },
    "Лучница": {
        "emoji": "🏹",
        "hp": 80,
        "damage": (18, 28),
        "rarity": "Обычный",
        "special": "Двойной выстрел (2 атаки)"
    },
    "Король Варваров": {
        "emoji": "👑",
        "hp": 130,
        "damage": (12, 22),
        "rarity": "Эпический",
        "special": "Ярость (+50% урона при HP<30%)"
    },
    "Королева Лучниц": {
        "emoji": "👸",
        "hp": 90,
        "damage": (25, 40),
        "rarity": "Легендарный",
        "special": "Стрела возмездия (x2 урона)"
    }
}

# Список врагов
ENEMIES = [
    {"name": "Гоблин", "emoji": "👺", "hp": 30, "damage": (5, 12)},
    {"name": "Волк", "emoji": "🐺", "hp": 45, "damage": (8, 15)},
    {"name": "Орк", "emoji": "👹", "hp": 60, "damage": (10, 18)},
    {"name": "Тролль", "emoji": "🧌", "hp": 80, "damage": (7, 14)},
    {"name": "Босс-Дракон", "emoji": "🐲", "hp": 150, "damage": (15, 30)}
]

# ========== ФУНКЦИИ БАЗЫ ДАННЫХ ==========
def register_user(user_id, username):
    cursor.execute('INSERT OR IGNORE INTO players (user_id, username) VALUES (?, ?)', (user_id, username))
    conn.commit()

def get_squad(user_id):
    cursor.execute('SELECT unit_name, unit_level FROM squad WHERE user_id=? AND is_active=1', (user_id,))
    return cursor.fetchall()

def add_unit(user_id, unit_name):
    cursor.execute('INSERT INTO squad (user_id, unit_name) VALUES (?, ?)', (user_id, unit_name))
    conn.commit()

def get_player_stats(user_id):
    cursor.execute('SELECT gold, level, exp FROM players WHERE user_id=?', (user_id,))
    return cursor.fetchone()

def update_player_stats(user_id, gold=None, exp=None):
    if gold is not None:
        cursor.execute('UPDATE players SET gold=? WHERE user_id=?', (gold, user_id))
    if exp is not None:
        cursor.execute('UPDATE players SET exp=exp+? WHERE user_id=?', (exp, user_id))
        # Проверка на повышение уровня
        cursor.execute('SELECT level, exp FROM players WHERE user_id=?', (user_id,))
        level, current_exp = cursor.fetchone()
        exp_needed = level * 50
        if current_exp >= exp_needed:
            cursor.execute('UPDATE players SET level=level+1, exp=0 WHERE user_id=?', (user_id,))
    conn.commit()

def save_battle_state(user_id, enemy, player_hp, player_damage, defending=False):
    cursor.execute('''
    INSERT OR REPLACE INTO battle_state 
    (user_id, enemy_name, enemy_emoji, enemy_hp, enemy_damage_min, enemy_damage_max, player_hp, player_damage, defending)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (user_id, enemy['name'], enemy['emoji'], enemy['hp'], enemy['damage'][0], enemy['damage'][1], player_hp, player_damage, defending))
    conn.commit()

def get_battle_state(user_id):
    cursor.execute('SELECT * FROM battle_state WHERE user_id=?', (user_id,))
    result = cursor.fetchone()
    if result:
        return {
            'enemy': {
                'name': result[1],
                'emoji': result[2],
                'hp': result[3],
                'damage': (result[4], result[5])
            },
            'player_hp': result[6],
            'player_damage': result[7],
            'defending': bool(result[8])
        }
    return None

def clear_battle_state(user_id):
    cursor.execute('DELETE FROM battle_state WHERE user_id=?', (user_id,))
    conn.commit()

# ========== ИГРОВАЯ ЛОГИКА ==========
def calculate_team_power(user_id):
    squad = get_squad(user_id)
    if not squad:
        return 0, 0
    total_hp = 0
    total_damage = 0
    for unit_name, level in squad:
        stats = UNITS[unit_name]
        hp = stats["hp"] + (level - 1) * 10
        dmg_min, dmg_max = stats["damage"]
        dmg = dmg_min + (level - 1) * 3
        total_hp += hp
        total_damage += dmg
    return total_hp, total_damage

def generate_enemy(user_id):
    cursor.execute('SELECT level FROM players WHERE user_id=?', (user_id,))
    player_level = cursor.fetchone()[0]
    
    if player_level <= 3:
        enemy_pool = ENEMIES[:3]
    elif player_level <= 5:
        enemy_pool = ENEMIES[:4]
    else:
        enemy_pool = ENEMIES
    
    enemy = random.choice(enemy_pool)
    scale = 1 + (player_level - 1) * 0.2
    return {
        "name": enemy["name"],
        "emoji": enemy["emoji"],
        "hp": int(enemy["hp"] * scale),
        "damage": (int(enemy["damage"][0] * scale), int(enemy["damage"][1] * scale))
    }

def battle_round(player_power, enemy, player_id):
    player_hp, player_damage = player_power
    enemy_hp = enemy["hp"]
    enemy_damage = random.randint(*enemy["damage"])
    
    player_attack = random.randint(1, player_damage)
    enemy_hp -= player_attack
    
    if enemy_hp > 0:
        player_hp -= enemy_damage
    
    return {
        "player_hp": max(0, player_hp),
        "enemy_hp": max(0, enemy_hp),
        "player_damage": player_attack,
        "enemy_damage": enemy_damage,
        "victory": enemy_hp <= 0,
        "defeat": player_hp <= 0
    }

# ========== КЛАВИАТУРЫ ==========
def main_menu_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("⚔️ В бой!", callback_data="battle"),
        InlineKeyboardButton("📦 Открыть сундук", callback_data="chest"),
        InlineKeyboardButton("👥 Мой отряд", callback_data="squad"),
        InlineKeyboardButton("📊 Статистика", callback_data="stats"),
        InlineKeyboardButton("🎯 Прокачка", callback_data="upgrade"),
        InlineKeyboardButton("🎁 Ежедневный бонус", callback_data="daily")
    )
    return kb

def battle_keyboard():
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("⚔️ Атаковать", callback_data="attack"),
        InlineKeyboardButton("🛡️ Защита", callback_data="defend"),
        InlineKeyboardButton("💥 Спецприём", callback_data="special")
    )
    return kb

# ========== ОБРАБОТЧИКИ КОМАНД ==========
@dp.message_handler(commands=['start'])
async def start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or message.from_user.first_name
    register_user(user_id, username)
    
    # Проверяем, есть ли уже отряд
    squad = get_squad(user_id)
    if not squad:
        starter_units = ["Лучница", "Король Варваров"]
        for unit in starter_units:
            add_unit(user_id, unit)
        welcome_text = "Ты получил стартовый отряд:\n🏹 Лучница\n👑 Король Варваров\n\n"
    else:
        welcome_text = "Рад снова тебя видеть!\n\n"
    
    await message.answer(
        f"🏰 Добро пожаловать в Squad Busters, {username}!\n\n"
        f"{welcome_text}"
        "Собирай сквад, сражайся и становись сильнее!\n"
        "🎁 Не забудь забрать ежедневный бонус!",
        reply_markup=main_menu_keyboard()
    )

@dp.callback_query_handler(lambda c: c.data == "daily")
async def daily_bonus(call: types.CallbackQuery):
    user_id = call.from_user.id
    cursor.execute('SELECT last_daily FROM players WHERE user_id=?', (user_id,))
    result = cursor.fetchone()
    last_daily = result[0] if result else None
    
    now = datetime.now()
    if last_daily:
        last_date = datetime.strptime(last_daily, '%Y-%m-%d')
        if last_date.date() == now.date():
            await call.answer("Ты уже получил сегодняшний бонус! Приходи завтра 🎁")
            return
    
    # Даём бонус
    gold_bonus = random.randint(30, 60)
    exp_bonus = random.randint(10, 25)
    cursor.execute('UPDATE players SET gold=gold+?, exp=exp+?, last_daily=? WHERE user_id=?', 
                  (gold_bonus, exp_bonus, now.strftime('%Y-%m-%d'), user_id))
    conn.commit()
    
    await call.message.edit_text(
        f"🎁 **Ежедневный бонус получен!**\n\n"
        f"💰 +{gold_bonus} золота\n"
        f"⭐️ +{exp_bonus} опыта\n\n"
        f"Приходи завтра за новым бонусом!",
        reply_markup=main_menu_keyboard()
    )

@dp.callback_query_handler(lambda c: c.data == "squad")
async def show_squad(call: types.CallbackQuery):
    user_id = call.from_user.id
    squad = get_squad(user_id)
    
    if not squad:
        await call.message.edit_text(
            "😅 У тебя пока нет бойцов! Открой сундук.",
            reply_markup=main_menu_keyboard()
        )
        return
    
    text = "👥 **Твой отряд:**\n\n"
    total_power = 0
    for unit_name, level in squad:
        stats = UNITS[unit_name]
        emoji = stats["emoji"]
        damage = stats["damage"][0] + (level - 1) * 3
        hp = stats["hp"] + (level - 1) * 10
        text += f"{emoji} **{unit_name}** (Ур. {level})\n"
        text += f"   ❤️ {hp}  ⚔️ {damage}\n"
        text += f"   ✨ {stats['special']}\n\n"
        total_power += hp + damage
    
    team_hp, team_dmg = calculate_team_power(user_id)
    text += f"📊 **Общая сила:** {team_hp + team_dmg}"
    text += f"\n❤️ Суммарное HP: {team_hp}"
    text += f"\n⚔️ Суммарный урон: {team_dmg}"
    
    await call.message.edit_text(text, reply_markup=main_menu_keyboard())

@dp.callback_query_handler(lambda c: c.data == "stats")
async def show_stats(call: types.CallbackQuery):
    user_id = call.from_user.id
    gold, level, exp = get_player_stats(user_id)
    exp_needed = level * 50
    
    text = f"📊 **Твоя статистика:**\n\n"
    text += f"🏅 Уровень: {level}\n"
    text += f"⭐️ Опыт: {exp}/{exp_needed}\n"
    text += f"💰 Золото: {gold}\n\n"
    
    squad = get_squad(user_id)
    text += f"👥 Бойцов в отряде: {len(squad)}"
    
    await call.message.edit_text(text, reply_markup=main_menu_keyboard())

@dp.callback_query_handler(lambda c: c.data == "chest")
async def open_chest(call: types.CallbackQuery):
    user_id = call.from_user.id
    gold, level, exp = get_player_stats(user_id)
    
    if gold < 50:
        await call.answer("Недостаточно золота! Нужно 50 💰")
        return
    
    update_player_stats(user_id, gold=gold-50)
    
    unit_name = random.choice(list(UNITS.keys()))
    add_unit(user_id, unit_name)
    
    stats = UNITS[unit_name]
    await call.message.edit_text(
        f"📦 **Ты открыл сундук!**\n\n"
        f"{stats['emoji']} **{unit_name}**\n"
        f"Редкость: {stats['rarity']}\n"
        f"❤️ HP: {stats['hp']}\n"
        f"⚔️ Урон: {stats['damage'][0]}-{stats['damage'][1]}\n"
        f"✨ Способность: {stats['special']}\n\n"
        f"💰 Осталось золота: {gold-50}",
        reply_markup=main_menu_keyboard()
    )

@dp.callback_query_handler(lambda c: c.data == "battle")
async def start_battle(call: types.CallbackQuery):
    user_id = call.from_user.id
    squad = get_squad(user_id)
    
    if len(squad) < 2:
        await call.answer("Нужно минимум 2 бойца для боя!")
        return
    
    # Проверяем, есть ли незаконченный бой
    saved_battle = get_battle_state(user_id)
    if saved_battle:
        enemy = saved_battle['enemy']
        player_hp = saved_battle['player_hp']
        player_damage = saved_battle['player_damage']
        
        squad_text = ""
        for unit_name, level in squad[:3]:
            stats = UNITS[unit_name]
            squad_text += f"{stats['emoji']}"
        
        text = f"⚔️ **Битва продолжается!**\n\n"
        text += f"👤 Твой отряд: {squad_text}\n"
        text += f"❤️ Твоё HP: {player_hp}\n"
        text += f"👾 HP врага: {enemy['hp']}\n\n"
        text += "Твой ход!"
        
        await call.message.edit_text(text, reply_markup=battle_keyboard())
        return
    
    enemy = generate_enemy(user_id)
    player_hp, player_damage = calculate_team_power(user_id)
    
    save_battle_state(user_id, enemy, player_hp, player_damage)
    
    squad_text = ""
    for unit_name, level in squad[:3]:
        stats = UNITS[unit_name]
        squad_text += f"{stats['emoji']}"
    
    text = f"⚔️ **Новая битва!**\n\n"
    text += f"👤 Твой отряд: {squad_text}\n"
    text += f"👾 **Враг:** {enemy['emoji']} {enemy['name']}\n"
    text += f"❤️ HP врага: {enemy['hp']}\n"
    text += f"⚔️ Урон врага: {enemy['damage'][0]}-{enemy['damage'][1]}\n\n"
    text += f"❤️ Твоё HP: {player_hp}\n"
    text += f"⚔️ Твой урон: {player_damage}\n\n"
    text += "Твой ход! Выбери действие:"
    
    await call.message.edit_text(text, reply_markup=battle_keyboard())

@dp.callback_query_handler(lambda c: c.data in ["attack", "defend", "special"])
async def battle_action(call: types.CallbackQuery):
    user_id = call.from_user.id
    action = call.data
    
    battle_state = get_battle_state(user_id)
    if not battle_state:
        await call.answer("Битва уже закончена!")
        return
    
    enemy = battle_state['enemy']
    player_hp = battle_state['player_hp']
    player_damage = battle_state['player_damage']
    defending = battle_state['defending']
    
    # Ход игрока
    player_attack = 0
    
    if action == "attack":
        player_attack = random.randint(1, player_damage)
        enemy['hp'] -= player_attack
        action_text = f"⚔️ Ты нанёс {player_attack} урона!"
    
    elif action == "defend":
        defending = True
        action_text = "🛡️ Ты встал в защиту! (половина урона)"
        player_attack = 0
    
    elif action == "special":
        extra_damage = random.randint(10, 30)
        player_attack = random.randint(1, player_damage) + extra_damage
        enemy['hp'] -= player_attack
        action_text = f"💥 Спецприём! {player_attack} урона!"
    
    if enemy['hp'] <= 0:
        gold_reward = random.randint(20, 50)
        exp_reward = random.randint(10, 30)
        update_player_stats(user_id, gold=gold_reward, exp=exp_reward)
        clear_battle_state(user_id)
        
        await call.message.edit_text(
            f"🎉 **ПОБЕДА!**\n\n"
            f"{action_text}\n"
            f"👾 {enemy['emoji']} {enemy['name']} повержен!\n\n"
            f"💰 +{gold_reward} золота\n"
            f"⭐️ +{exp_reward} опыта",
            reply_markup=main_menu_keyboard()
        )
        return
    
    # Ход врага
    enemy_damage = random.randint(*enemy['damage'])
    if defending:
        enemy_damage = enemy_damage // 2
        defending_text = " (защита снизила урон!)"
    else:
        defending_text = ""
    
    player_hp -= enemy_damage
    
    if player_hp <= 0:
        clear_battle_state(user_id)
        await call.message.edit_text(
            f"💀 **ПОРАЖЕНИЕ!**\n\n"
            f"{action_text}\n"
            f"👾 {enemy['emoji']} {enemy['name']} нанёс {enemy_damage} урона{defending_text}\n\n"
            "Твой отряд пал в бою... Попробуй ещё раз!",
            reply_markup=main_menu_keyboard()
        )
        return
    
    # Сохраняем состояние боя
    save_battle_state(user_id, enemy, player_hp, player_damage, defending=False)
    
    squad = get_squad(user_id)
    squad_text = ""
    for unit_name, level in squad[:3]:
        stats = UNITS[unit_name]
        squad_text += f"{stats['emoji']}"
    
    text = f"⚔️ **Битва продолжается!**\n\n"
    text += f"{action_text}\n"
    text += f"👾 Враг нанёс {enemy_damage} урона{defending_text}\n\n"
    text += f"👤 Твой отряд: {squad_text}\n"
    text += f"❤️ Твоё HP: {player_hp}\n"
    text += f"👾 HP врага: {enemy['hp']}\n\n"
    text += "Твой ход:"
    
    await call.message.edit_text(text, reply_markup=battle_keyboard())

@dp.callback_query_handler(lambda c: c.data == "upgrade")
async def upgrade_menu(call: types.CallbackQuery):
    user_id = call.from_user.id
    squad = get_squad(user_id)
    
    if not squad:
        await call.answer("У тебя нет бойцов для прокачки!")
        return
    
    kb = InlineKeyboardMarkup(row_width=1)
    for unit_name, level in squad:
        stats = UNITS[unit_name]
        cost = level * 30
        kb.add(
            InlineKeyboardButton(
                f"{stats['emoji']} {unit_name} (Ур.{level}) -> {cost}💰",
                callback_data=f"upgrade_{unit_name}"
            )
        )
    kb.add(InlineKeyboardButton("🔙 Назад", callback_data="back_to_menu"))
    
    await call.message.edit_text(
        "🎯 **Прокачка бойцов:**\n\n"
        "Выбери кого прокачать:",
        reply_markup=kb
    )

@dp.callback_query_handler(lambda c: c.data.startswith("upgrade_"))
async def upgrade_unit(call: types.CallbackQuery):
    user_id = call.from_user.id
    unit_name = call.data.replace("upgrade_", "")
    
    gold, level, exp = get_player_stats(user_id)
    cursor.execute('SELECT unit_level FROM squad WHERE user_id=? AND unit_name=?', (user_id, unit_name))
    result = cursor.fetchone()
    
    if not result:
        await call.answer("Этого бойца нет в отряде!")
        return
    
    current_level = result[0]
    cost = current_level * 30
    
    if gold < cost:
        await call.answer(f"Недостаточно золота! Нужно {cost} 💰")
        return
    
    cursor.execute('UPDATE squad SET unit_level=unit_level+1 WHERE user_id=? AND unit_name=?', (user_id, unit_name))
    update_player_stats(user_id, gold=gold-cost)
    conn.commit()
    
    stats = UNITS[unit_name]
    new_hp = stats["hp"] + current_level * 10
    new_dmg = stats["damage"][0] + current_level * 3
    
    await call.message.edit_text(
        f"✅ **{stats['emoji']} {unit_name} повышен до Ур.{current_level+1}!**\n\n"
        f"❤️ HP: {new_hp}\n"
        f"⚔️ Урон: {new_dmg}\n"
        f"💰 Осталось золота: {gold-cost}",
        reply_markup=main_menu_keyboard()
    )

@dp.callback_query_handler(lambda c: c.data == "back_to_menu")
async def back_to_menu(call: types.CallbackQuery):
    await call.message.edit_text(
        "🏰 Главное меню:",
        reply_markup=main_menu_keyboard()
    )

@dp.message_handler(commands=['help'])
async def help_command(message: types.Message):
    help_text = """
🤖 **Squad Busters - помощь**

📖 **Основные команды:**
/start - Начать игру
/help - Эта справка

🎮 **Игровой процесс:**
1. Собирай отряд из бойцов
2. Сражайся с врагами
3. Прокачивай своих героев
4. Получай награды

💰 **Золото:** тратится на сундуки и прокачку
⭐️ **Опыт:** повышает твой уровень
🎁 **Ежедневный бонус:** забирай каждый день!

**Совет:** Собирай сбалансированный отряд!
"""
    await message.answer(help_text)

# ========== ФЕЙК-СЕРВЕР ДЛЯ RENDER ==========
from flask import Flask, jsonify
import threading

app = Flask(__name__)

@app.route('/')
def health_check():
    return jsonify({
        "status": "alive",
        "service": "Squad Busters Bot",
        "timestamp": datetime.now().isoformat()
    })

@app.route('/health')
def health():
    return jsonify({"status": "healthy"})

def run_flask():
    port = int(os.environ.get('PORT', 10000))
    app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)

def run_bot():
    executor.start_polling(dp, skip_updates=True)

# ========== ЗАПУСК ==========
if __name__ == '__main__':
    print("🤖 Squad Busters Bot запускается...")
    print(f"📦 База данных: {DB_PATH}")
    
    # Запускаем Flask в отдельном потоке
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    print(f"✅ Фейк-сервер запущен на порту {os.environ.get('PORT', 10000)}")
    
    # Запускаем бота
    print("✅ Бот запущен и готов к работе!")
    run_bot()

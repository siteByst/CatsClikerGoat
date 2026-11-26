import asyncio
import math
import sqlite3
import time
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import (
    BASE_MAX_ENERGY,
    BASE_TAP_POWER,
    BOT_TOKEN,
    DAILY_COOLDOWN_SEC,
    DAILY_REWARD,
    ENERGY_REGEN_PER_SEC,
    OFFLINE_CAP_HOURS,
)

DB_PATH = "clicker.db"


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0,
                energy INTEGER DEFAULT 100,
                max_energy INTEGER DEFAULT 100,
                tap_level INTEGER DEFAULT 1,
                energy_level INTEGER DEFAULT 1,
                profit_per_hour INTEGER DEFAULT 10,
                profit_level INTEGER DEFAULT 1,
                last_update INTEGER NOT NULL,
                last_daily INTEGER DEFAULT 0
            )
            """
        )
        conn.commit()


def get_tap_power(tap_level: int) -> int:
    return BASE_TAP_POWER + (tap_level - 1)


def get_upgrade_cost(current_level: int, base_cost: int = 50, factor: float = 1.65) -> int:
    return int(base_cost * (factor ** (current_level - 1)))


def sync_user_state(user_id: int, username: str | None = None) -> dict:
    now = int(time.time())
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()

        if row is None:
            conn.execute(
                """
                INSERT INTO users (
                    user_id, username, balance, energy, max_energy,
                    tap_level, energy_level, profit_per_hour, profit_level,
                    last_update, last_daily
                )
                VALUES (?, ?, 0, ?, ?, 1, 1, 10, 1, ?, 0)
                """,
                (user_id, username or "", BASE_MAX_ENERGY, BASE_MAX_ENERGY, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()

        elapsed = max(0, now - int(row["last_update"]))
        effective_elapsed = min(elapsed, OFFLINE_CAP_HOURS * 3600)

        passive_earned = (int(row["profit_per_hour"]) / 3600.0) * effective_elapsed
        new_balance = float(row["balance"]) + passive_earned

        max_energy = int(row["max_energy"])
        regen_amount = elapsed * ENERGY_REGEN_PER_SEC
        new_energy = min(max_energy, int(row["energy"]) + regen_amount)

        clean_username = username if username is not None else row["username"]

        conn.execute(
            """
            UPDATE users
            SET username = ?, balance = ?, energy = ?, last_update = ?
            WHERE user_id = ?
            """,
            (clean_username, new_balance, new_energy, now, user_id),
        )
        conn.commit()

        updated = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(updated)


def format_profile_text(user: dict, extra_note: str = "") -> str:
    tap_power = get_tap_power(int(user["tap_level"]))
    balance_int = math.floor(float(user["balance"]))
    note_block = f"\n\n💡 <i>{extra_note}</i>" if extra_note else ""

    return (
        f"🐹 <b>HAMSTER CLICKER</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🪙 Баланс: <b>{balance_int:,}</b> монет\n"
        f"⚡ Энергия: <b>{int(user['energy'])}</b> / <b>{int(user['max_energy'])}</b>\n"
        f"👆 За тап: <b>+{tap_power}</b>\n"
        f"🏭 Доход в час: <b>+{int(user['profit_per_hour']):,}/ч</b>"
        f"{note_block}"
    )


def main_keyboard(user: dict) -> InlineKeyboardMarkup:
    tap_power = get_tap_power(int(user["tap_level"]))
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🐹 ТАП (+{tap_power}) | ⚡ {int(user['energy'])}",
                    callback_data="tap",
                )
            ],
            [
                InlineKeyboardButton(text="📈 Улучшения", callback_data="upgrades"),
                InlineKeyboardButton(text="🎁 Бонус", callback_data="daily"),
            ],
            [
                InlineKeyboardButton(text="🏆 Топ", callback_data="top"),
                InlineKeyboardButton(text="🔄 Обновить", callback_data="home"),
            ],
        ]
    )


def upgrades_keyboard(user: dict) -> InlineKeyboardMarkup:
    tap_lvl = int(user["tap_level"])
    en_lvl = int(user["energy_level"])
    pr_lvl = int(user["profit_level"])

    tap_cost = get_upgrade_cost(tap_lvl, base_cost=50, factor=1.65)
    en_cost = get_upgrade_cost(en_lvl, base_cost=60, factor=1.6)
    pr_cost = get_upgrade_cost(pr_lvl, base_cost=80, factor=1.75)

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"👆 Сила тапа (Ур. {tap_lvl}) — {tap_cost} 🪙",
                    callback_data="buy_tap",
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"⚡ Лимит энергии (Ур. {en_lvl}) — {en_cost} 🪙",
                    callback_data="buy_energy",
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"🏭 Доход/час (Ур. {pr_lvl}) — {pr_cost} 🪙",
                    callback_data="buy_profit",
                )
            ],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="home")],
        ]
    )


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="home")]]
    )


dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    user = sync_user_state(message.from_user.id, message.from_user.username)
    await message.answer(
        format_profile_text(user, "Жми на хомяка, качай прибыль в час и забирай ежедневный бонус!"),
        reply_markup=main_keyboard(user),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "home")
async def cb_home(callback: CallbackQuery) -> None:
    user = sync_user_state(callback.from_user.id, callback.from_user.username)
    await callback.message.edit_text(
        format_profile_text(user),
        reply_markup=main_keyboard(user),
        parse_mode="HTML",
    )
    await callback.answer()


@dp.callback_query(F.data == "tap")
async def cb_tap(callback: CallbackQuery) -> None:
    user = sync_user_state(callback.from_user.id, callback.from_user.username)
    tap_power = get_tap_power(int(user["tap_level"]))
    current_energy = int(user["energy"])

    if current_energy < tap_power:
        await callback.answer("Не хватает энергии! Подождите восстановления.", show_alert=True)
        return

    new_balance = float(user["balance"]) + tap_power
    new_energy = current_energy - tap_power

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE users SET balance = ?, energy = ? WHERE user_id = ?",
            (new_balance, new_energy, callback.from_user.id),
        )
        conn.commit()

    user["balance"] = new_balance
    user["energy"] = new_energy

    await callback.message.edit_text(
        format_profile_text(user),
        reply_markup=main_keyboard(user),
        parse_mode="HTML",
    )
    await callback.answer(f"+{tap_power} 🪙")


@dp.callback_query(F.data == "upgrades")
async def cb_upgrades(callback: CallbackQuery) -> None:
    user = sync_user_state(callback.from_user.id, callback.from_user.username)
    balance_int = math.floor(float(user["balance"]))
    text = (
        f"📈 <b>УЛУЧШЕНИЯ</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🪙 Ваш баланс: <b>{balance_int:,}</b> монет\n\n"
        f"• <b>Сила тапа</b>: +{get_tap_power(int(user['tap_level']))} за клик\n"
        f"• <b>Лимит энергии</b>: {int(user['max_energy'])} ед. (+50 за уровень)\n"
        f"• <b>Доход/час</b>: +{int(user['profit_per_hour']):,}/ч (+25/ч за уровень)"
    )
    await callback.message.edit_text(
        text,
        reply_markup=upgrades_keyboard(user),
        parse_mode="HTML",
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("buy_"))
async def cb_buy_upgrade(callback: CallbackQuery) -> None:
    user = sync_user_state(callback.from_user.id, callback.from_user.username)
    action = callback.data
    balance = float(user["balance"])

    if action == "buy_tap":
        lvl = int(user["tap_level"])
        cost = get_upgrade_cost(lvl, base_cost=50, factor=1.65)
        if balance < cost:
            await callback.answer("Недостаточно монет!", show_alert=True)
            return
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "UPDATE users SET balance = ?, tap_level = ? WHERE user_id = ?",
                (balance - cost, lvl + 1, callback.from_user.id),
            )
            conn.commit()
        msg = f"Сила тапа прокачана до {lvl + 1} ур.!"

    elif action == "buy_energy":
        lvl = int(user["energy_level"])
        cost = get_upgrade_cost(lvl, base_cost=60, factor=1.6)
        if balance < cost:
            await callback.answer("Недостаточно монет!", show_alert=True)
            return
        new_max = int(user["max_energy"]) + 50
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "UPDATE users SET balance = ?, energy_level = ?, max_energy = ?, energy = ? WHERE user_id = ?",
                (balance - cost, lvl + 1, new_max, new_max, callback.from_user.id),
            )
            conn.commit()
        msg = f"Лимит энергии увеличен до {new_max}!"

    elif action == "buy_profit":
        lvl = int(user["profit_level"])
        cost = get_upgrade_cost(lvl, base_cost=80, factor=1.75)
        if balance < cost:
            await callback.answer("Недостаточно монет!", show_alert=True)
            return
        new_profit = int(user["profit_per_hour"]) + 25
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "UPDATE users SET balance = ?, profit_level = ?, profit_per_hour = ? WHERE user_id = ?",
                (balance - cost, lvl + 1, new_profit, callback.from_user.id),
            )
            conn.commit()
        msg = f"Доход в час вырос до {new_profit}/ч!"
    else:
        await callback.answer()
        return

    refreshed = sync_user_state(callback.from_user.id, callback.from_user.username)
    balance_int = math.floor(float(refreshed["balance"]))
    text = (
        f"📈 <b>УЛУЧШЕНИЯ</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🪙 Ваш баланс: <b>{balance_int:,}</b> монет\n\n"
        f"✅ <i>{msg}</i>"
    )
    await callback.message.edit_text(
        text,
        reply_markup=upgrades_keyboard(refreshed),
        parse_mode="HTML",
    )
    await callback.answer(msg)


@dp.callback_query(F.data == "daily")
async def cb_daily(callback: CallbackQuery) -> None:
    user = sync_user_state(callback.from_user.id, callback.from_user.username)
    now = int(time.time())
    last_daily = int(user["last_daily"])
    remaining = DAILY_COOLDOWN_SEC - (now - last_daily)

    if remaining > 0:
        hours = remaining // 3600
        minutes = (remaining % 3600) // 60
        await callback.answer(
            f"Бонус будет доступен через {hours} ч {minutes} мин",
            show_alert=True,
        )
        return

    new_balance = float(user["balance"]) + DAILY_REWARD
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "UPDATE users SET balance = ?, last_daily = ? WHERE user_id = ?",
            (new_balance, now, callback.from_user.id),
        )
        conn.commit()

    await callback.answer(f"Получено +{DAILY_REWARD} 🪙!", show_alert=True)
    refreshed = sync_user_state(callback.from_user.id, callback.from_user.username)
    await callback.message.edit_text(
        format_profile_text(refreshed, f"Ежедневный бонус +{DAILY_REWARD} монет зачислен!"),
        reply_markup=main_keyboard(refreshed),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "top")
async def cb_top(callback: CallbackQuery) -> None:
    sync_user_state(callback.from_user.id, callback.from_user.username)
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT user_id, username, balance FROM users ORDER BY balance DESC LIMIT 10"
        ).fetchall()

    lines = ["🏆 <b>ТОП-10 ИГРОКОВ</b>", "━━━━━━━━━━━━━━━━━━"]
    medals = ["🥇", "🥈", "🥉"]
    for idx, r in enumerate(rows):
        prefix = medals[idx] if idx < 3 else f"{idx + 1}."
        name = f"@{r['username']}" if r["username"] else f"Игрок {r['user_id']}"
        lines.append(f"{prefix} {name} — <b>{math.floor(float(r['balance'])):,}</b> 🪙")

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=back_keyboard(),
        parse_mode="HTML",
    )
    await callback.answer()


async def main() -> None:
    init_db()
    bot = Bot(token=BOT_TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

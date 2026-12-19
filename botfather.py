import asyncio
from datetime import datetime
import json
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

# --- SOZLAMALAR ---
BOT_TOKEN = "9039730976:AAFzP0XheJyCZFPL-q4L-oq-BjvYiW_KsY0"
WEBAPP_URL = "https://startup-daily.netlify.app/"
WELCOME_IMAGE = "https://images.unsplash.com/photo-1484480974693-6ca0a78fb36b?w=1200&q=80"

# O'zingizning Telegram ID raqamingiz (kunlik eslatma uchun, @userinfobot dan olasiz)
ADMIN_CHAT_ID = 8947491725  # Masalan: 123456789

# Har necha daqiqada tugatilmagan vazifalarni eslatib tursin (masalan: 120 = 2 soat)
REMINDER_INTERVAL_MIN = 120

# Foydalanuvchilarning oxirgi yuborgan tugatilmagan vazifalari shu yerda saqlanadi
USER_PENDING_TASKS: dict[int, list[dict]] = {}

# Focus Mode holati: {chat_id: {"title": str, "cat": str, "interval": int, "task": asyncio.Task, "waiting": bool, "active": bool}}
USER_FOCUS: dict[int, dict] = {}

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def get_focus_interval_keyboard() -> InlineKeyboardMarkup:
    """Focus vaqt oralig'ini tanlash tugmalari."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="10 min", callback_data="focus_int:10"),
            InlineKeyboardButton(text="15 min", callback_data="focus_int:15"),
        ],
        [
            InlineKeyboardButton(text="30 min", callback_data="focus_int:30"),
            InlineKeyboardButton(text="60 min", callback_data="focus_int:60"),
        ],
        [InlineKeyboardButton(text="⏹ Focusni to‘xtatish", callback_data="focus_stop")],
    ])


def get_focus_check_keyboard() -> InlineKeyboardMarkup:
    """Tekshiruv xabari tugmalari."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Ha, ishlayapman", callback_data="focus_yes")],
        [InlineKeyboardButton(text="⏹ To‘xtatish", callback_data="focus_stop")],
    ])


def stop_focus_task(chat_id: int):
    """Foydalanuvchining Focus siklini to'xtatadi."""
    state = USER_FOCUS.get(chat_id)
    if state:
        state["active"] = False
        state["waiting"] = False
        t = state.get("task")
        if t and not t.done():
            t.cancel()
        USER_FOCUS.pop(chat_id, None)


async def focus_check_loop(chat_id: int):
    """Tanlangan intervalda 'Ishlayapsanmi?' deb so'raydi; javob bo'lmasa 5 min ichida qayta so'raydi."""
    while True:
        state = USER_FOCUS.get(chat_id)
        if not state or not state.get("active"):
            break

        interval_min = int(state.get("interval", 30))
        title = state.get("title", "Vazifa")

        # 1) Asosiy intervalni kutamiz
        await asyncio.sleep(interval_min * 60)
        state = USER_FOCUS.get(chat_id)
        if not state or not state.get("active"):
            break

        # 2) So'raymiz va javob kutamiz (agar javob bermasa har 5 min da qayta so'raymiz)
        state["waiting"] = True
        while state.get("active") and state.get("waiting"):
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=(
                        f"🎯 <b>Focus tekshiruvi!</b>\n\n"
                        f"Vazifa: <b>{title}</b>\n"
                        f"Ishlayapsanmi?"
                    ),
                    parse_mode="HTML",
                    reply_markup=get_focus_check_keyboard(),
                )
            except Exception as e:
                logging.error(f"Focus xabari xatosi ({chat_id}): {e}")
                break

            # Javob kutish: 5 daqiqa (300 soniya)
            await asyncio.sleep(5 * 60)
            state = USER_FOCUS.get(chat_id)
            if not state or not state.get("active"):
                return


@dp.callback_query(F.data.startswith("focus_int:"))
async def cb_focus_interval(callback: CallbackQuery):
    """Foydalanuvchi intervalni tanlaganda Focus siklini boshlaydi."""
    chat_id = callback.message.chat.id
    minutes = int(callback.data.split(":")[1])
    state = USER_FOCUS.get(chat_id)
    if not state:
        await callback.answer("Avval ilovada Focus tugmasini bosing.", show_alert=True)
        return

    old_task = state.get("task")
    if old_task and not old_task.done():
        old_task.cancel()

    state["interval"] = minutes
    state["active"] = True
    state["waiting"] = False
    state["task"] = asyncio.create_task(focus_check_loop(chat_id))

    await callback.message.edit_text(
        f"🔥 <b>Focus boshlandi!</b>\n\n"
        f"📌 Vazifa: <b>{state['title']}</b>\n"
        f"⏱ Har <b>{minutes} daqiqada</b> «Ishlayapsanmi?» deb so‘rab turaman.\n"
        f"Agar javob bermasangiz, 5 daqiqadan keyin yana eslataman.",
        parse_mode="HTML",
    )
    await callback.answer(f"Har {minutes} daqiqada so‘rayman!")


@dp.callback_query(F.data == "focus_yes")
async def cb_focus_yes(callback: CallbackQuery):
    """Foydalanuvchi 'Ha, ishlayapman' deganda."""
    chat_id = callback.message.chat.id
    state = USER_FOCUS.get(chat_id)
    if not state or not state.get("active"):
        await callback.answer("Focus faol emas.", show_alert=True)
        return

    state["waiting"] = False
    await callback.message.edit_text(
        f"👏 <b>Ha, davom et!</b>\n\n"
        f"📌 <b>{state['title']}</b> bo‘yicha zo‘r ketyapsiz!\n"
        f"Yana <b>{state['interval']} daqiqadan</b> keyin so‘rayman. 💪",
        parse_mode="HTML",
    )
    await callback.answer("Barakalla, davom et!")


@dp.callback_query(F.data == "focus_stop")
async def cb_focus_stop(callback: CallbackQuery):
    """Focus rejimini to'xtatish."""
    chat_id = callback.message.chat.id
    stop_focus_task(chat_id)
    await callback.message.edit_text(
        "⏹ <b>Focus rejimi to‘xtatildi.</b>\nDam olib, yana boshlashingiz mumkin!",
        parse_mode="HTML",
    )
    await callback.answer("Focus to‘xtatildi")



def get_open_keyboard() -> InlineKeyboardMarkup:
    """Mini App ni ochadigan asosiy tugma."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Open 🚀", web_app=WebAppInfo(url=WEBAPP_URL))]
    ])


def get_reply_webapp_keyboard() -> ReplyKeyboardMarkup:
    """sendData (vazifa eslatmalari va tabrik) ishlashi uchun pastki keyboard tugma."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Kunlik Reja 🚀", web_app=WebAppInfo(url=WEBAPP_URL))]
        ],
        resize_keyboard=True,
    )


@dp.message(F.web_app_data)
async def handle_webapp_data(message: Message):
    """Mini App dan kelgan batafsil vazifa hisobotini va Focus Mode signallarini qabul qiladi."""
    logging.info(f"WEB_APP_DATA KELDI: {message.web_app_data.data}")
    try:
        data = json.loads(message.web_app_data.data)
    except Exception as e:
        logging.error(f"JSON xato: {e}")
        return

    action = data.get("action")

    if action == "focus_start":
        title = data.get("title", "Vazifa")
        cat = data.get("cat", "")
        stop_focus_task(message.chat.id)
        USER_FOCUS[message.chat.id] = {
            "title": title,
            "cat": cat,
            "interval": 0,
            "active": True,
            "task": None,
            "waiting": False,
        }
        await message.answer(
            f"🎯 <b>Focus Mode yoqildi!</b>\n\n"
            f"Vazifa: <b>{title}</b> [{cat}]\n\n"
            f"Qancha vaqtda so‘rab turay?",
            parse_mode="HTML",
            reply_markup=get_focus_interval_keyboard(),
        )
        return

    if action == "focus_stop":
        stop_focus_task(message.chat.id)
        await message.answer("⏹ <b>Focus Mode to‘xtatildi.</b>", parse_mode="HTML")
        return

    if action == "report":
        total = int(data.get("total", 0))
        done_list = data.get("done", [])
        pending_list = data.get("pending", [])
        streak = int(data.get("streak", 0))
        date_str = data.get("date", "")
        done_count = len(done_list)
        pct = round((done_count / total) * 100) if total else 0

        USER_PENDING_TASKS[message.chat.id] = pending_list

        lines = [
            f"📋 <b>Kunlik Batafsil Hisobot ({date_str})</b>",
            f"📊 Umumiy natija: <b>{done_count}/{total} ({pct}%)</b>",
            f"🔥 Ketma-ketlik (Streak): <b>{streak} kun</b>\n",
        ]

        if pending_list:
            lines.append("⏳ <b>Hali qilishingiz kerak bo‘lgan vazifalar:</b>")
            for idx, item in enumerate(pending_list, 1):
                t = item.get("title", "Vazifa")
                c = item.get("cat", "")
                m = int(item.get("min", 0))
                min_txt = f" — ⏱ {m} daqiqa" if m > 0 else ""
                lines.append(f"  {idx}. <b>{t}</b> [{c}]{min_txt}")
            lines.append("")
        else:
            lines.append("🎉 <b>Barcha vazifalar to‘liq bajarilgan!</b>\n")

        if done_list:
            lines.append("✅ <b>Bajarib bo‘lingan vazifalar:</b>")
            for idx, item in enumerate(done_list, 1):
                t = item.get("title", "Vazifa")
                c = item.get("cat", "")
                lines.append(f"  {idx}. <s>{t}</s> [{c}]")
            lines.append("")

        if pending_list:
            lines.append("👉 <i>Yuqoridagi qolgan vazifalarni bajarib, ilovada belgilab qo‘yishni unutmang!</i>")

        await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(CommandStart())
async def cmd_start(message: Message):
    """Foydalanuvchi /start bosganda rasm va Open tugmasini yuboradi."""
    name = message.from_user.first_name or "Do'stim"
    caption = (
        f"Assalomu alaykum, <b>{name}</b>! 👋\n\n"
        "<b>Kunlik Reja — IELTS & Python</b> ilovasiga xush kelibsiz.\n"
        "Bugungi vazifalaringizni belgilash, taymer bilan ishlash va o‘sish "
        "grafigingizni kuzatish uchun pastdagi tugmani bosing:"
    )
    await message.answer_photo(
        photo=WELCOME_IMAGE,
        caption=caption,
        parse_mode="HTML",
        reply_markup=get_open_keyboard(),
    )
    await message.answer(
        "👇 Vazifa hisoboti va Focus Mode ishlashi uchun pastdagi tugmadan kiring:",
        reply_markup=get_reply_webapp_keyboard(),
    )


async def daily_reminder():
    """Har kuni soat 09:00 da ADMIN_CHAT_ID ga eslatma yuboradi."""
    if not ADMIN_CHAT_ID:
        return
    last_sent_date = None
    while True:
        now = datetime.now()
        if now.hour == 9 and now.minute == 0 and last_sent_date != now.date():
            last_sent_date = now.date()
            try:
                await bot.send_message(
                    chat_id=ADMIN_CHAT_ID,
                    text="🌅 <b>Xayrli tong!</b> Bugungi rejalaringizni belgilab oling!",
                    parse_mode="HTML",
                    reply_markup=get_reply_webapp_keyboard(),
                )
            except Exception as e:
                logging.error(f"Kunlik eslatma xatosi: {e}")
        await asyncio.sleep(30)


async def auto_task_reminder():
    """Tugatilmagan vazifalar bo'lsa, foydalanuvchini avtomatik chaqirib eslatadi."""
    while True:
        await asyncio.sleep(REMINDER_INTERVAL_MIN * 60)
        current = datetime.now()
        # Kechasi (22:00 dan 09:00 gacha) bezovta qilmaydi
        if current.hour < 9 or current.hour >= 22:
            continue

        for chat_id, pending_list in list(USER_PENDING_TASKS.items()):
            if not pending_list:
                continue
            task_lines = [
                f"  {idx}. <b>{item.get('title', 'Vazifa')}</b> [{item.get('cat', '')}]"
                for idx, item in enumerate(pending_list, 1)
            ]
            text = (
                "🔔 <b>Hey! Vazifalaringizni tugating!</b>\n\n"
                "Sizda hali bajarilmagan vazifalar qolgan:\n"
                + "\n".join(task_lines)
                + "\n\n💪 Hoziroq ilovaga kirib tugatib qo‘ying!"
            )
            try:
                await bot.send_message(
                    chat_id=chat_id,
                    text=text,
                    parse_mode="HTML",
                    reply_markup=get_reply_webapp_keyboard(),
                )
            except Exception as e:
                logging.error(f"Avto-eslatma xatosi ({chat_id}): {e}")


async def main():
    asyncio.create_task(daily_reminder())
    asyncio.create_task(auto_task_reminder())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
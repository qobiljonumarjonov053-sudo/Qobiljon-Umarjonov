"""Gaminga — Telegram uchun mini-o'yinlar boti.

O'yinlar: son topish, viktorina, tosh-qaychi-qog'oz, zar. Ballar va reyting SQLite'da saqlanadi.
Ishga tushirish:  BOT_TOKEN .env faylida bo'lsin, keyin  python bot.py
"""
import asyncio
import logging
import os
import random
from pathlib import Path

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import db
import phrases
import pvp
from questions import QUESTIONS

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("gaminga")

QUIZ_LEN = 5          # bir viktorinadagi savollar soni
GUESS_MAX_TRIES = 7   # son topishda urinishlar soni


def load_token() -> str:
    env = Path(__file__).with_name(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "BOT_TOKEN" and value.strip():
                os.environ.setdefault("BOT_TOKEN", value.strip())
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise SystemExit("BOT_TOKEN topilmadi. .env faylini yarating (.env.example ga qarang).")
    return token


def name_of(update: Update) -> str:
    u = update.effective_user
    return u.full_name or u.username or str(u.id)


SOLO_WIN_DIAMONDS = 2


def cheer(update: Update, outcome: str) -> str:
    """O'yin oxiridagi chiroyli so'z: outcome = win | lose | draw."""
    first = update.effective_user.first_name or name_of(update)
    return "\n\n" + getattr(phrases, outcome)(first)


def save(update: Update, points: int, won: bool) -> int:
    total = db.record(update.effective_user.id, name_of(update), points, won)
    if won:
        db.add_diamonds(update.effective_user.id, SOLO_WIN_DIAMONDS)
    return total


# ---------- Umumiy buyruqlar ----------

MENU = InlineKeyboardMarkup([
    [InlineKeyboardButton("🔢 Son topish", callback_data="menu:son"),
     InlineKeyboardButton("🧠 Viktorina", callback_data="menu:viktorina")],
    [InlineKeyboardButton("✊ Tosh-qaychi-qog'oz", callback_data="menu:tqq"),
     InlineKeyboardButton("🎲 Zar", callback_data="menu:zar")],
    [InlineKeyboardButton("👥 Onlayn (do'st / raqib)", callback_data="menu:onlayn")],
    [InlineKeyboardButton("💎 Olmoslar", callback_data="menu:olmos"),
     InlineKeyboardButton("🎁 Bonus", callback_data="menu:bonus")],
    [InlineKeyboardButton("🏆 Reyting", callback_data="menu:top"),
     InlineKeyboardButton("👤 Profil", callback_data="menu:profil")],
])

HELP = (
    "🎮 <b>Gaminga</b> — mini-o'yinlar boti!\n\n"
    "/son — 1 dan 100 gacha sonni top (to'g'ri topsang +10 gacha ball)\n"
    "/viktorina — 5 ta savol, har to'g'ri javob +2 ball\n"
    "/tqq — tosh-qaychi-qog'oz (g'alaba +3, durang +1)\n"
    "/zar — bot bilan zar tashlash (g'alaba +3)\n"
    "👥 /onlayn — do'st yoki notanish raqib bilan o'ynash, 💎 tikib!\n"
    "💎 /olmos — olmoslaringiz, 🎁 /bonus — kunlik sovg'a\n"
    "/top — eng yaxshi o'yinchilar\n"
    "/profil — sening natijalaring\n"
    "/bekor — joriy o'yinni to'xtatish, /chiqish — onlayn o'yindan chiqish\n\n"
    "Har g'alaba +2 💎 beradi."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db.ensure(update.effective_user.id, name_of(update))
    if context.args and context.args[0].startswith("join_"):
        await pvp.join_by_code(update, context, context.args[0][5:])
        return
    await update.effective_message.reply_text(
        f"Salom, {update.effective_user.first_name}! 👋\n\n{HELP}\n\nQaysi o'yinni o'ynaymiz?",
        parse_mode=ParseMode.HTML,
        reply_markup=MENU,
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP, parse_mode=ParseMode.HTML, reply_markup=MENU)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    had_guess = context.user_data.pop("guess", None)
    had_quiz = context.user_data.pop("quiz", None)
    had = had_guess or had_quiz or pvp.leave_queue(context, update.effective_user.id)
    await update.effective_message.reply_text(
        "O'yin to'xtatildi. 👌" if had else "Hozir faol o'yin yo'q.", reply_markup=MENU
    )


async def top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.top(10)
    if not rows:
        await update.effective_message.reply_text("Hali hech kim o'ynamagan. Birinchi bo'l! /son")
        return
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>Eng yaxshi o'yinchilar</b>\n"]
    for i, r in enumerate(rows):
        mark = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{mark} {escape(r['name'])} — <b>{r['points']}</b> ball ({r['wins']} g'alaba)")
    await update.effective_message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


async def profil(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    p = db.profile(update.effective_user.id)
    if p is None:
        await update.effective_message.reply_text("Sen hali o'ynamading. /start bosib boshlab ko'r!")
        return
    await update.effective_message.reply_text(
        f"👤 <b>{escape(p['name'])}</b>\n"
        f"⭐ Ball: <b>{p['points']}</b>\n"
        f"💎 Olmos: <b>{p['diamonds']}</b>\n"
        f"🏅 O'rin: {p['rank']}\n"
        f"✅ G'alabalar: {p['wins']} / {p['games']} o'yin",
        parse_mode=ParseMode.HTML,
    )


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------- 🔢 Son topish ----------

async def guess_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["guess"] = {"number": random.randint(1, 100), "tries": 0}
    await update.effective_message.reply_text(
        f"🔢 Men 1 dan 100 gacha son o'yladim. {GUESS_MAX_TRIES} ta urinishda top!\n"
        "Sonni yozib yubor 👇"
    )


async def guess_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    game = context.user_data.get("guess")
    if not game:
        return
    text = update.effective_message.text.strip()
    if not text.isdigit():
        await update.effective_message.reply_text("Faqat son yoz (1–100) yoki /bekor.")
        return
    n = int(text)
    game["tries"] += 1
    left = GUESS_MAX_TRIES - game["tries"]
    if n == game["number"]:
        pts = max(10 - (game["tries"] - 1), 3)
        total = save(update, pts, won=True)
        del context.user_data["guess"]
        await update.effective_message.reply_text(
            f"🎉 Topding! Son {n} edi. {game['tries']}-urinishda!\n+{pts} ball (jami {total})." + cheer(update, "win"),
            reply_markup=MENU,
        )
    elif left == 0:
        save(update, 0, won=False)
        del context.user_data["guess"]
        await update.effective_message.reply_text(
            f"😔 Urinishlar tugadi. Men {game['number']} ni o'ylagandim.\nYana o'ynaysizmi? /son" + cheer(update, "lose"),
            reply_markup=MENU,
        )
    else:
        hint = "⬆️ Kattaroq" if n < game["number"] else "⬇️ Kichikroq"
        await update.effective_message.reply_text(f"{hint}! Qolgan urinishlar: {left}")


# ---------- 🧠 Viktorina ----------

def quiz_markup(user_id: int, q_index: int) -> InlineKeyboardMarkup:
    _, options, _ = QUESTIONS[q_index]
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(opt, callback_data=f"quiz:{user_id}:{i}")] for i, opt in enumerate(options)]
    )


async def quiz_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    order = random.sample(range(len(QUESTIONS)), k=min(QUIZ_LEN, len(QUESTIONS)))
    context.user_data["quiz"] = {"order": order, "pos": 0, "correct": 0}
    await send_question(update.effective_message, update.effective_user.id, context)


async def send_question(message, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    quiz = context.user_data["quiz"]
    q_index = quiz["order"][quiz["pos"]]
    await message.reply_text(
        f"🧠 Savol {quiz['pos'] + 1}/{len(quiz['order'])}\n\n{QUESTIONS[q_index][0]}",
        reply_markup=quiz_markup(user_id, q_index),
    )


async def quiz_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    _, owner, choice = query.data.split(":")
    if int(owner) != query.from_user.id:
        await query.answer("Bu savol senga emas 🙂 O'zing /viktorina bosib boshla!", show_alert=True)
        return
    quiz = context.user_data.get("quiz")
    if not quiz:
        await query.answer("Bu viktorina tugagan.")
        return
    q_index = quiz["order"][quiz["pos"]]
    question, options, right = QUESTIONS[q_index]
    ok = int(choice) == right
    quiz["correct"] += ok
    await query.answer("✅ To'g'ri!" if ok else "❌ Noto'g'ri")
    await query.edit_message_text(
        f"{question}\n\n{'✅' if ok else '❌'} Javob: {options[right]}"
    )
    quiz["pos"] += 1
    if quiz["pos"] < len(quiz["order"]):
        await send_question(query.message, query.from_user.id, context)
        return
    correct, total_q = quiz["correct"], len(quiz["order"])
    del context.user_data["quiz"]
    pts = correct * 2
    won = correct > total_q // 2
    total = save(update, pts, won=won)
    await query.message.reply_text(
        f"🏁 Viktorina tugadi! {correct}/{total_q} to'g'ri.\n+{pts} ball (jami {total})."
        + cheer(update, "win" if won else "lose"),
        reply_markup=MENU,
    )


# ---------- ✊ Tosh-qaychi-qog'oz ----------

RPS = {"tosh": "✊ Tosh", "qaychi": "✌️ Qaychi", "qogoz": "✋ Qog'oz"}
BEATS = {"tosh": "qaychi", "qaychi": "qogoz", "qogoz": "tosh"}


async def rps_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(v, callback_data=f"rps:{uid}:{k}") for k, v in RPS.items()]])
    await update.effective_message.reply_text("Tanla! 👇", reply_markup=kb)


async def rps_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    _, owner, mine = query.data.split(":")
    if int(owner) != query.from_user.id:
        await query.answer("Bu o'yin senga emas 🙂 /tqq bosib o'zing o'yna!", show_alert=True)
        return
    bot = random.choice(list(RPS))
    if mine == bot:
        result, pts, won = "🤝 Durang!", 1, False
    elif BEATS[mine] == bot:
        result, pts, won = "🎉 Sen yutding!", 3, True
    else:
        result, pts, won = "😈 Men yutdim!", 0, False
    total = save(update, pts, won)
    await query.answer()
    await query.edit_message_text(
        f"Sen: {RPS[mine]}\nMen: {RPS[bot]}\n\n{result} +{pts} ball (jami {total})"
        + cheer(update, "win" if won else "draw" if pts == 1 else "lose"),
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔁 Yana", callback_data="menu:tqq")]]),
    )


# ---------- 🎲 Zar ----------

async def dice_game(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    await msg.reply_text("Sen tashlaysan... 🎲")
    you = (await msg.reply_dice(emoji="🎲")).dice.value
    await asyncio.sleep(1)
    await msg.reply_text("Endi men... 🎲")
    me = (await msg.reply_dice(emoji="🎲")).dice.value
    await asyncio.sleep(4)  # zar animatsiyasi tugashini kutamiz
    if you > me:
        result, pts, won = "🎉 Sen yutding!", 3, True
    elif you == me:
        result, pts, won = "🤝 Durang!", 1, False
    else:
        result, pts, won = "😈 Men yutdim!", 0, False
    total = save(update, pts, won)
    await msg.reply_text(f"Sen: {you}, men: {me}\n{result} +{pts} ball (jami {total})"
        + cheer(update, "win" if won else "draw" if pts == 1 else "lose"),
        reply_markup=MENU,
    )


# ---------- Menyu tugmalari ----------

MENU_ACTIONS = {
    "son": guess_start,
    "viktorina": quiz_start,
    "tqq": rps_start,
    "zar": dice_game,
    "top": top,
    "profil": profil,
    "onlayn": pvp.online_menu,
    "olmos": pvp.balance,
    "bonus": pvp.bonus,
}


async def menu_click(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.callback_query.answer()
    action = MENU_ACTIONS.get(update.callback_query.data.split(":", 1)[1])
    if action:
        await action(update, context)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.exception("Xatolik", exc_info=context.error)


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands([
        BotCommand("start", "Boshlash va menyu"),
        BotCommand("son", "Son topish o'yini"),
        BotCommand("viktorina", "Viktorina"),
        BotCommand("tqq", "Tosh-qaychi-qog'oz"),
        BotCommand("zar", "Zar tashlash"),
        BotCommand("onlayn", "Do'st yoki raqib bilan o'ynash"),
        BotCommand("olmos", "Mening olmoslarim"),
        BotCommand("bonus", "Kunlik olmos bonusi"),
        BotCommand("chiqish", "Onlayn o'yindan chiqish"),
        BotCommand("top", "Reyting"),
        BotCommand("profil", "Mening natijalarim"),
        BotCommand("bekor", "O'yinni to'xtatish"),
    ])
    await app.bot.set_my_short_description("🎮 Mini-o'yinlar, do'stlar bilan onlayn o'yin va 💎 olmoslar!")
    await app.bot.set_my_description(
        "🎮 Gaminga — o'yinlar boti!\n\n"
        "🔢 Son topish, 🧠 viktorina, ✊ tosh-qaychi-qog'oz, 🎲 zar\n"
        "👥 Do'stlar yoki notanish raqiblar bilan onlayn o'yin\n"
        "💎 Olmos yig'ing, 🏆 reytingda birinchi bo'ling!\n\n"
        "Boshlash uchun START tugmasini bosing 👇"
    )
    me = await app.bot.get_me()
    log.info("Gaminga ishga tushdi: @%s", me.username)


def build_app(token: str) -> Application:
    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler(["yordam", "help"], help_cmd))
    app.add_handler(CommandHandler("bekor", cancel))
    app.add_handler(CommandHandler("son", guess_start))
    app.add_handler(CommandHandler("viktorina", quiz_start))
    app.add_handler(CommandHandler("tqq", rps_start))
    app.add_handler(CommandHandler("zar", dice_game))
    app.add_handler(CommandHandler("top", top))
    app.add_handler(CommandHandler("profil", profil))
    pvp.register(app)
    app.add_handler(CallbackQueryHandler(menu_click, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(quiz_answer, pattern=r"^quiz:"))
    app.add_handler(CallbackQueryHandler(rps_answer, pattern=r"^rps:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, guess_text))
    app.add_error_handler(on_error)
    return app


async def run_webhook(app: Application, base_url: str, port: int) -> None:
    """Hosting (Render va h.k.) uchun: Telegram yangilanishlarni HTTP orqali yuboradi.
    GET /  -> "OK" (uyg'oq ushlab turuvchi ping uchun), POST /telegram -> bot yangilanishi."""
    import hashlib
    import json

    import tornado.web

    secret = hashlib.sha256(app.bot.token.encode()).hexdigest()[:32]

    class Health(tornado.web.RequestHandler):
        def get(self):
            self.write("Gaminga ishlayapti ✅")

        def head(self):
            self.set_status(200)

    class Hook(tornado.web.RequestHandler):
        async def post(self):
            if self.request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
                self.set_status(403)
                return
            update = Update.de_json(json.loads(self.request.body), app.bot)
            await app.update_queue.put(update)

    server = tornado.web.Application([(r"/", Health), (r"/telegram", Hook)]).listen(port)
    async with app:
        await app.start()
        await app.bot.set_webhook(
            f"{base_url.rstrip('/')}/telegram",
            secret_token=secret,
            allowed_updates=Update.ALL_TYPES,
        )
        log.info("Webhook rejimi: %s (port %s)", base_url, port)
        try:
            await asyncio.Event().wait()
        finally:
            server.stop()
            await app.stop()


def main() -> None:
    db.init()
    app = build_app(load_token())
    base_url = os.environ.get("WEBHOOK_URL") or os.environ.get("RENDER_EXTERNAL_URL")
    if base_url:
        asyncio.run(run_webhook(app, base_url, int(os.environ.get("PORT", "10000"))))
    else:
        log.info("Polling rejimi (lokal)")
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

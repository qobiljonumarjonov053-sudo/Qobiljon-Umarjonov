"""Gaminga — onlayn o'yinlar: do'st bilan (taklif havolasi) yoki tasodifiy raqib bilan.

O'yinlar 3 raunddan 2 tasida yutgan g'olib bo'ladi. Ikkala o'yinchi STAKE olmos tikadi, g'olib hammasini oladi.
Onlayn o'yin faqat bot bilan shaxsiy chatda o'ynaladi: har kim o'z yurishini boshqasi ko'rmasdan tanlaydi.
"""
import asyncio
import itertools
import logging
import random
import secrets
from urllib.parse import quote, urlencode
from dataclasses import dataclass, field

from telegram import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

import db
import phrases

log = logging.getLogger("gaminga.pvp")

STAKE = 10          # har bir o'yinchi tikadigan olmos
WIN_ROUNDS = 2      # g'alaba uchun kerak bo'lgan raundlar
MAX_ROUNDS = 7      # shuncha raunddan keyin ham g'olib bo'lmasa — durang
MOVE_TIMEOUT = 60   # yurish uchun soniyalar; o'tib ketsa — mag'lubiyat
WIN_POINTS = 5      # onlayn g'alaba uchun reyting balli

GAMES = {"tqq": "✊ Tosh-qaychi-qog'oz", "zar": "🎲 Zar dueli"}
RPS = {"tosh": "✊", "qaychi": "✌️", "qogoz": "✋"}
BEATS = {"tosh": "qaychi", "qaychi": "qogoz", "qogoz": "tosh"}

_ids = itertools.count(1)


@dataclass
class Match:
    game: str
    players: list[int]
    names: dict[int, str]
    id: int = field(default_factory=lambda: next(_ids))
    round: int = 1
    score: dict[int, int] = field(default_factory=dict)
    moves: dict[int, object] = field(default_factory=dict)

    def __post_init__(self):
        self.score = {p: 0 for p in self.players}

    def other(self, uid: int) -> int:
        return self.players[1] if uid == self.players[0] else self.players[0]


def _state(context: ContextTypes.DEFAULT_TYPE) -> dict:
    s = context.bot_data
    s.setdefault("queue", {})          # o'yin -> kutayotgan user_id
    s.setdefault("invites", {})        # kod -> (host_id, o'yin)
    s.setdefault("matches", {})        # match_id -> Match
    s.setdefault("player_match", {})   # user_id -> match_id
    return s


def _name(user) -> str:
    return user.first_name or user.username or "O'yinchi"


def in_match(context, uid: int) -> Match | None:
    s = _state(context)
    mid = s["player_match"].get(uid)
    return s["matches"].get(mid) if mid else None


def leave_queue(context, uid: int) -> bool:
    """/bekor uchun: navbatdan va o'z takliflaridan chiqaradi."""
    s = _state(context)
    left = False
    for game, waiting in list(s["queue"].items()):
        if waiting == uid:
            del s["queue"][game]
            left = True
    for code, (host, _) in list(s["invites"].items()):
        if host == uid:
            del s["invites"][code]
            left = True
    return left


# ---------- Menyu ----------

async def online_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if update.effective_chat.type != ChatType.PRIVATE:
        me = await context.bot.get_me()
        await msg.reply_text(f"👥 Onlayn o'yin bot bilan shaxsiy chatda o'ynaladi: @{me.username}")
        return
    uid = update.effective_user.id
    db.ensure(uid, _name(update.effective_user))
    kb = [[InlineKeyboardButton(title, callback_data=f"on:{g}")] for g, title in GAMES.items()]
    await msg.reply_text(
        f"👥 <b>Onlayn o'yin</b>\n\n"
        f"Ikkalangiz {STAKE} 💎 tikasiz, g'olib {STAKE * 2} 💎 va +{WIN_POINTS} ball oladi.\n"
        f"3 raunddan 2 tasida yutgan g'olib. Sizda: <b>{db.diamonds(uid)} 💎</b>\n\n"
        "Qaysi o'yin?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )


async def choose_game(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    game = q.data.split(":")[1]
    await q.answer()
    await q.edit_message_text(
        f"{GAMES[game]}\n\nKim bilan o'ynaysiz?",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔍 Tasodifiy raqib", callback_data=f"onr:{game}")],
            [InlineKeyboardButton("👥 Do'stni taklif qilish", callback_data=f"oni:{game}")],
        ]),
    )


async def _can_play(update: Update, context) -> bool:
    uid = update.effective_user.id
    db.ensure(uid, _name(update.effective_user))
    if in_match(context, uid):
        await update.effective_message.reply_text("Siz allaqachon o'yindasiz. Chiqish: /chiqish")
        return False
    if db.diamonds(uid) < STAKE:
        await update.effective_message.reply_text(
            f"Onlayn o'yin uchun {STAKE} 💎 kerak, sizda {db.diamonds(uid)} 💎.\n"
            "Kunlik bonus oling: /bonus yoki oddiy o'yinlarda yuting 💪"
        )
        return False
    return True


async def random_opponent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    game = q.data.split(":")[1]
    uid = q.from_user.id
    if not await _can_play(update, context):
        return
    s = _state(context)
    leave_queue(context, uid)
    waiting = s["queue"].get(game)
    if waiting and waiting != uid and not in_match(context, waiting):
        del s["queue"][game]
        await q.edit_message_text("✅ Raqib topildi!")
        await start_match(context, game, waiting, uid)
        return
    s["queue"][game] = uid
    await q.edit_message_text(
        f"🔍 {GAMES[game]} uchun raqib qidirilmoqda...\n"
        "Kimdir qo'shilishi bilan o'yin boshlanadi. Bekor qilish: /bekor"
    )


async def invite_friend(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    game = q.data.split(":")[1]
    if not await _can_play(update, context):
        return
    leave_queue(context, q.from_user.id)
    code = secrets.token_urlsafe(6)
    _state(context)["invites"][code] = (q.from_user.id, game)
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start=join_{code}"
    inviter = q.from_user.first_name or "Do'stingiz"
    share_text = f"🎮 {inviter} sizni Gaminga'da {GAMES[game]} o'yiniga chaqiryapti! Bosing va o'ynaymiz 👇"
    share_url = "https://t.me/share/url?" + urlencode({"url": link, "text": share_text}, quote_via=quote)
    await q.edit_message_text(
        f"👥 <b>Do'stingizni taklif qiling!</b>\n\n"
        f"1️⃣ <b>📋 Havolani nusxalash</b> tugmasini bosing\n"
        f"2️⃣ Do'stingiz bilan chatni oching va havolani joylang (Вставить / Paste)\n"
        f"3️⃣ Do'stingiz havolani bosishi bilan {GAMES[game]} boshlanadi 🎮\n\n"
        f"Havola:\n<code>{link}</code>",
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 Havolani nusxalash", copy_text=CopyTextButton(link))],
            [InlineKeyboardButton("📤 Do'stga yuborish", url=share_url)],
            [InlineKeyboardButton("❌ Bekor qilish", callback_data="onx")],
        ]),
    )


async def cancel_invite(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    leave_queue(context, q.from_user.id)
    await q.edit_message_text("Taklif bekor qilindi. Yana o'ynash: /onlayn")


async def join_by_code(update: Update, context: ContextTypes.DEFAULT_TYPE, code: str) -> None:
    """/start join_<kod> orqali chaqiriladi."""
    s = _state(context)
    invite = s["invites"].get(code)
    if not invite:
        await update.effective_message.reply_text("Bu taklif eskirgan yoki allaqachon ishlatilgan. /onlayn")
        return
    host, game = invite
    uid = update.effective_user.id
    if host == uid:
        await update.effective_message.reply_text("Bu sizning taklifingiz 🙂 Havolani do'stingizga yuboring.")
        return
    if not await _can_play(update, context):
        return
    if in_match(context, host):
        del s["invites"][code]
        await update.effective_message.reply_text("Do'stingiz hozir boshqa o'yinda. Keyinroq urinib ko'ring.")
        return
    del s["invites"][code]
    leave_queue(context, uid)
    await start_match(context, game, host, uid)


# ---------- O'yin jarayoni ----------

async def start_match(context, game: str, a: int, b: int) -> None:
    names = {}
    for uid in (a, b):
        chat = await context.bot.get_chat(uid)
        names[uid] = chat.first_name or "O'yinchi"
    if not db.take_stake([a, b], STAKE):
        for uid in (a, b):
            await context.bot.send_message(uid, f"😕 O'yin boshlanmadi: kimdadir {STAKE} 💎 yetmadi. /bonus")
        return
    m = Match(game=game, players=[a, b], names=names)
    s = _state(context)
    s["matches"][m.id] = m
    for uid in (a, b):
        s["player_match"][uid] = m.id
        await context.bot.send_message(
            uid,
            f"🎮 <b>{GAMES[game]}</b>\nRaqibingiz: <b>{_esc(names[m.other(uid)])}</b>\n"
            f"Bank: {STAKE * 2} 💎. Har yurish uchun {MOVE_TIMEOUT} soniya. Chiqish: /chiqish",
            parse_mode="HTML",
        )
    await send_round(context, m)


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def send_round(context, m: Match) -> None:
    m.moves = {}
    score = " : ".join(str(m.score[p]) for p in m.players)
    for uid in m.players:
        if m.game == "tqq":
            kb = [[InlineKeyboardButton(e, callback_data=f"mv:{m.id}:{k}") for k, e in RPS.items()]]
            text = f"Raund {m.round} (hisob {score}). Tanlang 👇"
        else:
            kb = [[InlineKeyboardButton("🎲 Tashlash", callback_data=f"mv:{m.id}:roll")]]
            text = f"Raund {m.round} (hisob {score}). Zarni tashlang 👇"
        await context.bot.send_message(uid, text, reply_markup=InlineKeyboardMarkup(kb))
    asyncio.create_task(_timeout(context, m.id, m.round))


async def _timeout(context, match_id: int, round_no: int) -> None:
    await asyncio.sleep(MOVE_TIMEOUT)
    m = _state(context)["matches"].get(match_id)
    if not m or m.round != round_no:
        return
    idle = [p for p in m.players if p not in m.moves]
    if len(idle) == 2:
        await finish(context, m, winner=None, reason="⏰ Ikkalangiz ham yurmadingiz — o'yin bekor, olmoslar qaytarildi.")
    elif len(idle) == 1:
        await finish(context, m, winner=m.other(idle[0]), reason="⏰ Raqib vaqtida yurmadi.")


async def move(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    _, mid, choice = q.data.split(":")
    m = _state(context)["matches"].get(int(mid))
    uid = q.from_user.id
    if not m or uid not in m.players:
        await q.answer("Bu o'yin tugagan.")
        return
    if uid in m.moves:
        await q.answer("Siz yurdingiz, raqibni kutamiz ⏳")
        return
    await q.answer()
    if m.game == "tqq":
        m.moves[uid] = choice
        await q.edit_message_text(f"Siz: {RPS[choice]}. Raqib kutilmoqda ⏳")
    else:
        await q.edit_message_reply_markup(None)
        dice = await context.bot.send_dice(uid, emoji="🎲")
        m.moves[uid] = dice.dice.value
    other = m.other(uid)
    if other not in m.moves:
        await context.bot.send_message(other, "⚡ Raqib yurdi, navbat sizda!")
        return
    await resolve_round(context, m)


async def resolve_round(context, m: Match) -> None:
    a, b = m.players
    ma, mb = m.moves[a], m.moves[b]
    if m.game == "zar":
        await asyncio.sleep(4)  # zar animatsiyasi
        winner = a if ma > mb else b if mb > ma else None
        shown = {a: f"🎲 {ma}", b: f"🎲 {mb}"}
    else:
        winner = None if ma == mb else a if BEATS[ma] == mb else b
        shown = {a: RPS[ma], b: RPS[mb]}
    if winner:
        m.score[winner] += 1
    for uid in m.players:
        o = m.other(uid)
        verdict = "🤝 Durang" if winner is None else "✅ Raundni yutdingiz!" if winner == uid else "❌ Raundni yutqazdingiz"
        await context.bot.send_message(
            uid,
            f"Siz: {shown[uid]}  |  {_esc(m.names[o])}: {shown[o]}\n{verdict}  "
            f"(hisob {m.score[uid]} : {m.score[o]})",
            parse_mode="HTML",
        )
    champ = next((p for p in m.players if m.score[p] >= WIN_ROUNDS), None)
    if champ:
        await finish(context, m, winner=champ)
    elif m.round >= MAX_ROUNDS:
        await finish(context, m, winner=None, reason="🤝 O'yin durang — olmoslar qaytarildi.")
    else:
        m.round += 1
        await send_round(context, m)


async def finish(context, m: Match, winner: int | None, reason: str = "") -> None:
    s = _state(context)
    if s["matches"].pop(m.id, None) is None:
        return  # allaqachon tugagan
    for uid in m.players:
        s["player_match"].pop(uid, None)
    again = InlineKeyboardMarkup([[InlineKeyboardButton("🔁 Yana o'ynash", callback_data=f"on:{m.game}")]])
    if winner is None:
        for uid in m.players:
            bal = db.add_diamonds(uid, STAKE)
            await context.bot.send_message(uid, f"{reason}\nSizda: {bal} 💎\n\n{phrases.draw(m.names[uid])}", reply_markup=again)
        return
    loser = m.other(winner)
    bal = db.add_diamonds(winner, STAKE * 2)
    db.record(winner, m.names[winner], WIN_POINTS, won=True)
    db.record(loser, m.names[loser], 0, won=False)
    await context.bot.send_message(
        winner, f"{reason}\n🏆 Siz g'olib! +{STAKE * 2} 💎, +{WIN_POINTS} ball. Sizda: {bal} 💎".strip()
        + f"\n\n{phrases.win(m.names[winner])}",
        reply_markup=again,
    )
    await context.bot.send_message(
        loser, f"{reason}\n😔 {m.names[winner]} yutdi. Sizda: {db.diamonds(loser)} 💎".strip()
        + f"\n\n{phrases.lose(m.names[loser])}",
        reply_markup=again,
    )


async def quit_match(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    m = in_match(context, uid)
    if not m:
        left = leave_queue(context, uid)
        await update.effective_message.reply_text("Qidiruv bekor qilindi." if left else "Siz hozir onlayn o'yinda emassiz.")
        return
    other = m.other(uid)
    await context.bot.send_message(other, "🏳️ Raqib o'yindan chiqib ketdi.")
    await finish(context, m, winner=other, reason="🏳️ Siz o'yindan chiqdingiz.")


# ---------- 💎 Olmoslar ----------

async def bonus(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    db.ensure(uid, _name(update.effective_user))
    ok, value = db.claim_bonus(uid)
    if ok:
        await update.effective_message.reply_text(f"🎁 +{db.DAILY_BONUS} 💎 kunlik bonus! Sizda: {value} 💎")
    else:
        h, mnt = divmod(value // 60, 60)
        await update.effective_message.reply_text(f"⏳ Keyingi bonus {h} soat {mnt} daqiqadan keyin.")


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    db.ensure(uid, _name(update.effective_user))
    await update.effective_message.reply_text(
        f"💎 Sizda <b>{db.diamonds(uid)}</b> olmos.\n\n"
        f"Qanday olish mumkin:\n• /bonus — har kuni +{db.DAILY_BONUS} 💎\n"
        "• Oddiy o'yinlarda g'alaba — +2 💎\n"
        f"• /onlayn — raqibni yeng va {STAKE * 2} 💎 yut!",
        parse_mode="HTML",
    )


def register(app: Application) -> None:
    app.add_handler(CommandHandler("onlayn", online_menu))
    app.add_handler(CommandHandler("chiqish", quit_match))
    app.add_handler(CommandHandler("bonus", bonus))
    app.add_handler(CommandHandler("olmos", balance))
    app.add_handler(CallbackQueryHandler(choose_game, pattern=r"^on:"))
    app.add_handler(CallbackQueryHandler(random_opponent, pattern=r"^onr:"))
    app.add_handler(CallbackQueryHandler(invite_friend, pattern=r"^oni:"))
    app.add_handler(CallbackQueryHandler(move, pattern=r"^mv:"))
    app.add_handler(CallbackQueryHandler(cancel_invite, pattern=r"^onx$"))

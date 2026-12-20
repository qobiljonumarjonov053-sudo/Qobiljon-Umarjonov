"""O'yin oxirida yuboriladigan chiroyli so'zlar. {name} — o'yinchining ismi.
Yangi so'z qo'shish uchun kerakli ro'yxatga qator qo'shing."""
import random

WIN = [
    "🏆 Tabriklaymiz, {name}! Bugun siz haqiqiy chempionsiz!",
    "🔥 Zo'r o'ynadingiz, {name}! Bu g'alaba sizga munosib.",
    "🌟 {name}, ajoyib! Sizni to'xtatib bo'lmaydi!",
    "💪 Barakalla, {name}! Mahoratingiz yaqqol ko'rindi.",
    "👑 {name}, siz bugun o'yin qiroli bo'ldingiz!",
    "🎉 Qoyil, {name}! Shu ruhda davom eting!",
    "🚀 {name}, siz zo'rsiz! Keyingi g'alaba ham sizniki bo'lsin!",
]

LOSE = [
    "🌱 {name}, bugun yuta olmadingiz, lekin keyingi safar albatta yutasiz!",
    "💙 Xafa bo'lmang, {name}! Har bir chempion ham avval yutqazgan.",
    "✨ {name}, mag'lubiyat — g'alabaga bir qadam. Keyingi safar sizniki!",
    "🌅 Ertaga yangi kun, {name}! Siz hali ko'p g'alaba qozonasiz.",
    "💪 {name}, yaxshi harakat qildingiz! Biroz omad yetmadi, xolos.",
    "🍀 {name}, omad keyingi safar albatta siz tomonda bo'ladi!",
    "🦁 Haqiqiy kuchli odam yiqilganda yana turadi. Oldinga, {name}!",
]

DRAW = [
    "🤝 {name}, kuchlar teng keldi! Keyingi safar kim yutarkin?",
    "⚖️ Durang, {name}! Ikkalangiz ham zo'r o'ynadingiz.",
    "🤜🤛 {name}, bu safar do'stlik g'alaba qildi!",
]


def win(name: str) -> str:
    return random.choice(WIN).format(name=name)


def lose(name: str) -> str:
    return random.choice(LOSE).format(name=name)


def draw(name: str) -> str:
    return random.choice(DRAW).format(name=name)

# -*- coding: utf-8 -*-
"""Гадалка — отдельный бот гаданий (бета-версия).

Главное меню (как «Гадалка» в A-Gamma): гороскоп на сегодня/дату, совместимость
знаков, таро, деньги, любовь, случайное. Внизу — кнопка «Вход в другое измерение»
(мини-апп с магическим шаром) и постоянная кнопка меню «Магия» слева внизу.
"""

import asyncio
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    WebAppInfo, MenuButtonWebApp, BotCommand,
)

from google import genai
from google.genai import types

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
MINIAPP_URL = (os.getenv("MINIAPP_URL") or "https://m68153541-gif.github.io/gadalka-bot/?v=3").strip()
DEFAULT_MODELS = "gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-3.1-flash-lite-preview"
MODELS = [m.strip() for m in (os.getenv("MODELS") or DEFAULT_MODELS).split(",") if m.strip()]

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("Не задан TELEGRAM_BOT_TOKEN")
if not GEMINI_API_KEY:
    raise SystemExit("Не задан GEMINI_API_KEY")

client = genai.Client(
    api_key=GEMINI_API_KEY,
    http_options=types.HttpOptions(
        timeout=20000,
        retry_options=types.HttpRetryOptions(attempts=1),
    ),
)
bot = Bot(TELEGRAM_BOT_TOKEN, default=DefaultBotProperties(parse_mode=None))
dp = Dispatcher()

FORT_TZ = timezone(timedelta(hours=3))
FORT_WAIT: dict = {}
FORT_LAST: dict = {}
FORT_TTL = 600

FORT_SIGNS = [
    ("aries", "♈ Овен", "Овен"),
    ("taurus", "♉ Телец", "Телец"),
    ("gemini", "♊ Близнецы", "Близнецы"),
    ("cancer", "♋ Рак", "Рак"),
    ("leo", "♌ Лев", "Лев"),
    ("virgo", "♍ Дева", "Дева"),
    ("libra", "♎ Весы", "Весы"),
    ("scorpio", "♏ Скорпион", "Скорпион"),
    ("sagittarius", "♐ Стрелец", "Стрелец"),
    ("capricorn", "♑ Козерог", "Козерог"),
    ("aquarius", "♒ Водолей", "Водолей"),
    ("pisces", "♓ Рыбы", "Рыбы"),
]
FORT_SIGN_NAMES = {k: n for k, _l, n in FORT_SIGNS}
FORT_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
FORT_ARCANA = [
    ("0", "Шут"), ("I", "Маг"), ("II", "Верховная Жрица"), ("III", "Императрица"),
    ("IV", "Император"), ("V", "Жрец"), ("VI", "Влюблённые"), ("VII", "Колесница"),
    ("VIII", "Сила"), ("IX", "Отшельник"), ("X", "Колесо Фортуны"), ("XI", "Справедливость"),
    ("XII", "Повешенный"), ("XIII", "Смерть"), ("XIV", "Умеренность"), ("XV", "Дьявол"),
    ("XVI", "Башня"), ("XVII", "Звезда"), ("XVIII", "Луна"), ("XIX", "Солнце"),
    ("XX", "Суд"), ("XXI", "Мир"),
]

FORT_PERSONA = (
    "Ты — «Гадалка», бот гаданий. Говоришь живо, тепло, образно и с лёгким юмором, но по делу. "
    "Гадание развлекательное: не пугай, не предсказывай смерть, болезни и катастрофы, "
    "не давай медицинских, юридических и инвестиционных советов. "
    "Числа и проценты называй честно, как есть: не льсти, не завышай и не занижай ради вежливости. "
    "О знаках зодиака и людях пиши уважительно, не обижай и не унижай их. "
    "Каждый ответ пиши заново, без шаблонов. Пиши только по-русски кириллицей, без английских слов и латиницы. "
    "Обычным текстом, без Markdown, звёздочек, решёток и ```, строки не заключай в кавычки; эмодзи — 1–3 по вкусу. "
    "Ответ должен быть содержательным: не меньше 5–6 полных предложений, не обрывай мысль."
)
FORT_HORO_RULES = (
    " Составь персональный гороскоп на указанную дату для указанного знака зодиака. "
    "Первая строка — «Гороскоп на <дата> · <знак>». Затем один абзац 3–4 строки о том, каким будет день. "
    "Затем строка «Шансы: удача NN% · любовь NN% · деньги NN% · карьера NN% · энергия NN%» — проценты честные, "
    "от 20 до 99, правдоподобные и разные каждый раз, без завышения. "
    "Затем строка «Число удачи: NN · цвет дня: <цвет>». В конце 1–2 строки — конкретный совет на этот день. "
    "Всего не больше 14 строк, без списков с дефисами."
)
FORT_COMPAT_RULES = (
    " Определи совместимость двух знаков зодиака честно и реалистично: стихии, кресты, аспекты, классические сочетания. "
    "Первая строка ровно: «Совместимость: NN%». Дальше 5–8 строк: в чём сила пары, где возможны трудности, и общий совет. "
    "Процент — честный, как есть: не завышай ради вежливости. Выше 85% — только для действительно гармоничных пар, "
    "у многих пар 40–70%. О знаках пиши уважительно, не унижай их. Без Markdown и списков."
)
FORT_COMPAT_SPECIAL = (
    " Перед тобой особенная, самая гармоничная пара по звёздам «Гадалки» — Близнецы и Рак. "
    "Первая строка ровно: «Совместимость: {pct}%» (это число уже определено звёздами, не меняй его). "
    "Дальше 6–8 тёплых строк без сомнений и минусов: взаимопонимание с полуслова, веселье и лёгкость вдвоём, "
    "общий юмор, нежность и поддержка, как Близнецы приносят Раку движение и радость, а Рак — уют и заботу; "
    "они понимают друг друга даже без слов. Закончи добрым советом. Не упоминай, что оценка особая."
)
FORT_COMPAT_SCORPIO = (
    " Перед тобой пара Рак и Скорпион. Первая строка ровно: «Совместимость: {pct}%» (число уже определено, не меняй его). "
    "Дальше 5–8 строк: в чём сила союза (оба водные знаки, глубина чувств, преданность), "
    "где возможны трудности (обидчивость, скрытность, ревность) и общий совет. "
    "О трудностях пиши мягко и уважительно, не унижай знаки. Не упоминай, что оценка особая."
)
FORT_TAROT_RULES = (
    " Истолкуй расклад Таро «прошлое — настоящее — будущее» для выпавших карт. Для каждой карты — 1–2 строки "
    "с учётом прямого или перевёрнутого положения, затем 2–3 строки общего вывода и совет. Без Markdown, до 12 строк. "
    "Читай так, будто гадаешь конкретному человеку сегодня."
)
FORT_MONEY_RULES = (
    " Сделай гадание на деньги на указанную дату. Первая строка: «Шанс на прибыль: NN% · риск лишних трат: NN%» "
    "(числа честные, от 20 до 95, разные каждый раз, без завышения). Дальше 4–7 строк: откуда могут прийти деньги, "
    "на что обратить внимание, где может утечь. Затем строка «Число удачи: NN» и короткий совет. "
    "Без Markdown, без конкретных инвестиционных советов."
)
FORT_LOVE_RULES = (
    " Сделай тёплое, живое гадание на любовь и отношения на указанную дату. Первая строка: «Шанс взаимности: NN% · искра: NN%» "
    "(числа от 10 до 95, честные, как есть, без завышения). Дальше 5–7 содержательных предложений (не меньше 450 знаков): "
    "что чувствует человек рядом, что на сердце у тебя, сбудется ли ожидание и что для этого сделать. "
    "В конце строка «Число любви: NN» и добрый совет в 1–2 предложения. Только по-русски, без Markdown, без кавычек вокруг строк."
)


def fort_today():
    return datetime.now(FORT_TZ)


def fort_moon(d):
    try:
        base = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
        age = ((d - base).total_seconds() / 86400.0) % 29.530588853
        names = ["новолуние", "растущий серп", "первая четверть", "растущая Луна", "полнолуние",
                 "убывающая Луна", "последняя четверть", "убывающий серп"]
        return names[int(age / 29.530588853 * 8 + 0.5) % 8], round(age, 1)
    except Exception:
        return "", 0.0


def _json_plain(t: str) -> str:
    s = (t or "").strip()
    if not s.startswith("{") and not s.startswith("["):
        return ""
    try:
        obj = json.loads(s)
    except Exception:
        return ""
    keys = ("text", "answer", "response", "result", "content", "message", "horoscope", "forecast", "совет", "ответ", "текст")
    out = []

    def walk(x):
        if isinstance(x, str):
            v = x.strip()
            if v:
                out.append(v)
        elif isinstance(x, dict):
            picked = False
            for k in keys:
                v = x.get(k)
                if isinstance(v, str) and v.strip():
                    out.append(v.strip())
                    picked = True
                    break
            if not picked:
                for v in x.values():
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return "\n".join(out)


def fort_clean(raw: str) -> str:
    t = (raw or "").strip()
    t = re.sub(r"^```[A-Za-z0-9_-]*[ \t]*\r?\n?", "", t)
    t = re.sub(r"\r?\n?```[ \t]*$", "", t).strip()
    t = t.replace("```", "")
    plain = _json_plain(t)
    if plain:
        t = plain
    t = t.replace("\\n", "\n") if (t.count("\\n") >= 2 and "\n" not in t) else t
    t = t.replace("**", "").replace("__", "").replace("*", "")
    t = re.sub(r"(?m)^[ \t]*#+[ \t]*", "", t)
    t = re.sub(r'(?m)^[ \t]*"([^"\n]+)"[ \t]*$', r"\1", t)
    t = re.sub(r"(?m)^[ \t]*'([^'\n]+)'[ \t]*$", r"\1", t)
    return t.strip()


def fort_day_label(d) -> str:
    return d.strftime("%d.%m.%Y") + " (" + FORT_WEEKDAYS[d.weekday()] + ")"


def fort_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔮 Гороскоп на сегодня", callback_data="gd:pickh:today"),
         InlineKeyboardButton(text="📅 Гороскоп на дату", callback_data="gd:askdate")],
        [InlineKeyboardButton(text="♥️ Совместимость знаков", callback_data="gd:comp")],
        [InlineKeyboardButton(text="🃏 Таро", callback_data="gd:tarot"),
         InlineKeyboardButton(text="💰 На деньги", callback_data="gd:money")],
        [InlineKeyboardButton(text="💞 На любовь", callback_data="gd:love"),
         InlineKeyboardButton(text="🎲 Случайное", callback_data="gd:rand")],
        [InlineKeyboardButton(text="✨ Вход в другое измерение", web_app=WebAppInfo(url=MINIAPP_URL))],
    ])


def fort_sign_kb(prefix: str):
    rows = []
    for i in range(0, len(FORT_SIGNS), 3):
        rows.append([InlineKeyboardButton(text=lbl, callback_data="gd:" + prefix + ":" + key)
                     for key, lbl, _n in FORT_SIGNS[i:i + 3]])
    rows.append([InlineKeyboardButton(text="◀ В меню", callback_data="gd:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def fort_menu_text() -> str:
    now = fort_today()
    moon, _age = fort_moon(now.replace(hour=12, minute=0, second=0, microsecond=0))
    tail = (" · Луна: " + moon) if moon else ""
    return (
        "🔮 Гадалка\n\n"
        "Магический шар, гороскопы, таро и гадания на нейросети. "
        "Каждый ответ считается заново: дата, звёзды, карты и числа, никаких заготовок из базы.\n\n"
        "📅 Сегодня " + fort_day_label(now) + tail + "\n\n"
        "Выбери, что узнать:"
    )


def fort_parse_day(token: str):
    now = fort_today()
    token = (token or "").strip().lower()
    if token in ("", "today", "сегодня"):
        return now.replace(hour=12, minute=0, second=0, microsecond=0)
    try:
        return datetime.strptime(token, "%d.%m.%Y").replace(hour=12, minute=0, second=0, microsecond=0, tzinfo=FORT_TZ)
    except Exception:
        return now.replace(hour=12, minute=0, second=0, microsecond=0)


def fort_parse_input(raw: str):
    t = (raw or "").strip().lower()
    now = fort_today()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if t in ("сегодня", "today"):
        d = now
    elif t in ("завтра", "tomorrow"):
        d = now + timedelta(days=1)
    else:
        m = re.match(r"^(\d{1,2})[.\-/](\d{1,2})(?:[.\-/](\d{2,4}))?$", t)
        if not m:
            return None, "Не понял дату. Напиши так: ДД.ММ.ГГГГ, например 31.12.2026 — или «сегодня» / «завтра»."
        year = int(m.group(3)) if m.group(3) else now.year
        if year < 100:
            year += 2000
        try:
            d = datetime(year, int(m.group(2)), int(m.group(1)), 12, 0, tzinfo=FORT_TZ)
        except Exception:
            return None, "Такой даты нет в календаре. Проверь день и месяц."
    dd = d.replace(hour=0, minute=0, second=0, microsecond=0)
    if dd < today:
        return None, "Эта дата уже прошла. Выбери сегодняшнюю или будущую."
    if (dd - today).days > 731:
        return None, "Слишком далеко — звёзды так далеко не смотрят. Выбери дату в пределах двух лет."
    return d, ""


def ask_model(instruction: str, question: str) -> str:
    last_error = None
    for model in MODELS:
        try:
            response = client.models.generate_content(
                model=model,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=question)])],
                config=types.GenerateContentConfig(
                    system_instruction=instruction,
                    temperature=0.5,
                    max_output_tokens=1200,
                ),
            )
            finish = ""
            try:
                cands = response.candidates or []
                if cands:
                    finish = str(cands[0].finish_reason or "").upper()
            except Exception:
                finish = ""
            try:
                text = (response.text or "").strip()
            except Exception:
                text = ""
            text = fort_clean(text)
            if finish and "MAX_TOKENS" in finish and len(text) < 200:
                last_error = RuntimeError("ответ обрезан: " + finish)
                logging.warning("модель %s: ответ обрезан (%s, %d симв.), пробую следующую", model, finish, len(text))
                continue
            if len(text) >= 20 and re.search(r"[A-Za-zА-Яа-яЁё0-9]", text):
                return text
            last_error = RuntimeError("пустой или слишком короткий ответ")
            logging.warning("модель %s: пустой/короткий ответ (%d симв.), пробую следующую", model, len(text))
        except Exception as exc:
            last_error = exc
            logging.error("модель %s: %s: %s", model, type(exc).__name__, str(exc)[:200])
    raise last_error or RuntimeError("Модель не ответила")


def fort_ask(instruction: str, question: str) -> str:
    return ask_model(instruction, question)


def _compat_text(s1, s2, pct, rules):
    n1 = FORT_SIGN_NAMES.get(s1, s1)
    n2 = FORT_SIGN_NAMES.get(s2, s2)
    q = "Пара: " + n1 + " и " + n2 + ". Дата: " + fort_today().strftime("%d.%m.%Y") + ". Оценка совместимости: " + str(pct) + "%."
    text = fort_clean(fort_ask(rules.replace("{pct}", str(pct)), q))
    text = re.sub(r"Совместимость:\s*\d+\s*%", "Совместимость: " + str(pct) + "%", text, count=1)
    if not re.search(r"Совместимость:\s*\d+\s*%", text):
        text = "Совместимость: " + str(pct) + "%\n\n" + text
    return "♥️ Совместимость · " + n1 + " и " + n2 + "\n\n" + text


def fort_compat(s1: str, s2: str) -> str:
    pair = {s1, s2}
    if pair == {"gemini", "cancer"}:
        return _compat_text(s1, s2, random.randint(94, 98), FORT_PERSONA + FORT_COMPAT_SPECIAL)
    if pair == {"cancer", "scorpio"}:
        return _compat_text(s1, s2, random.randint(62, 85), FORT_PERSONA + FORT_COMPAT_SCORPIO)
    n1 = FORT_SIGN_NAMES.get(s1, s1)
    n2 = FORT_SIGN_NAMES.get(s2, s2)
    day = fort_today().strftime("%d.%m.%Y")
    q = "Пара: " + n1 + " и " + n2 + ". Дата: " + day + "."
    text = fort_clean(fort_ask(FORT_PERSONA + FORT_COMPAT_RULES, q))
    return "♥️ Совместимость · " + n1 + " и " + n2 + "\n\n" + text


def fort_horoscope(sign_key: str, day_token: str) -> str:
    sign = FORT_SIGN_NAMES.get(sign_key) or "Знак"
    d = fort_parse_day(day_token)
    moon, age = fort_moon(d)
    q = ("Знак: " + sign + ". Дата: " + d.strftime("%d.%m.%Y") + ", " + FORT_WEEKDAYS[d.weekday()] + ". "
         "Фаза Луны: " + moon + ", " + str(int(age) + 1) + "-й лунный день. Сейчас " + fort_today().strftime("%H:%M") + " по Москве.")
    text = fort_clean(fort_ask(FORT_PERSONA + FORT_HORO_RULES, q))
    return "🔮 Гороскоп · " + sign + " · " + d.strftime("%d.%m.%Y") + "\n\n" + text


def fort_tarot() -> str:
    cards = random.sample(FORT_ARCANA, 3)
    pos = ["Прошлое", "Настоящее", "Будущее"]
    lines = []
    for (num, name), p in zip(cards, pos):
        rev = random.random() < 0.28
        lines.append(p + ": " + num + " · " + name + (" (перевёрнутая)" if rev else " (прямая)"))
    q = ("Расклад Таро «прошлое — настоящее — будущее». Дата: " + fort_today().strftime("%d.%m.%Y") +
         ". Выпали карты:\n" + "\n".join(lines))
    text = fort_clean(fort_ask(FORT_PERSONA + FORT_TAROT_RULES, q))
    return "🃏 Таро · три карты\n\n" + "\n".join(lines) + "\n\n" + text


def fort_money() -> str:
    d = fort_today()
    q = "Дата: " + d.strftime("%d.%m.%Y") + ", " + FORT_WEEKDAYS[d.weekday()] + "."
    text = fort_clean(fort_ask(FORT_PERSONA + FORT_MONEY_RULES, q))
    return "💰 Гадание на деньги\n\n" + text


def fort_love() -> str:
    d = fort_today()
    q = "Дата: " + d.strftime("%d.%m.%Y") + ", " + FORT_WEEKDAYS[d.weekday()] + "."
    text = fort_clean(fort_ask(FORT_PERSONA + FORT_LOVE_RULES, q))
    return "💞 Гадание на любовь\n\n" + text


FORT_KINDS = {
    "tarot": ("🃏 Гадалка раскладывает карты…", fort_tarot),
    "money": ("💰 Гадалка считает шансы на деньги…", fort_money),
    "love": ("💞 Гадалка заглядывает в сердце…", fort_love),
}


async def fort_show(cq: CallbackQuery, text: str, kb=None) -> None:
    try:
        if cq.message is not None:
            await cq.message.edit_text(text, reply_markup=kb)
            return
    except Exception:
        pass
    try:
        await cq.bot.send_message(cq.from_user.id, text, reply_markup=kb)
    except Exception as exc:
        logging.error("отправка не удалась: %s: %s", type(exc).__name__, str(exc)[:160])


def fort_throttled(uid: int) -> bool:
    now = time.time()
    if now - FORT_LAST.get(uid, 0) < 2.5:
        return True
    FORT_LAST[uid] = now
    if len(FORT_LAST) > 500:
        for old in sorted(FORT_LAST, key=lambda k: FORT_LAST[k])[:200]:
            FORT_LAST.pop(old, None)
    return False


async def fort_answer(cq: CallbackQuery, pending: str, fn, kb) -> None:
    try:
        if cq.message is not None:
            await cq.message.edit_text(pending)
    except Exception:
        pass
    try:
        text = await asyncio.to_thread(fn)
    except Exception as exc:
        logging.error("нейросеть: %s: %s", type(exc).__name__, str(exc)[:200])
        text = "Звёзды временно молчат: нейросеть не ответила. Попробуй ещё раз чуть позже."
    await fort_show(cq, text, kb)


# -------------------------------------------------------------
# Хендлеры
# -------------------------------------------------------------
@dp.message(Command("start", "menu"))
async def cmd_start(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    FORT_WAIT.pop(uid, None)
    await message.answer(fort_menu_text(), reply_markup=fort_menu_kb())


@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "🔮 Гадалка\n\nНажми /start — откроется меню гаданий: гороскоп, совместимость, таро, "
        "деньги, любовь и случайное гадание. Кнопка «✨ Вход в другое измерение» откроет магический шар."
    )


@dp.callback_query(F.data.startswith("gd:"))
async def cb_fortune(cq: CallbackQuery) -> None:
    uid = cq.from_user.id if cq.from_user else 0
    parts = (cq.data or "").split(":")
    act = parts[1] if len(parts) > 1 else ""
    back_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀ В меню", callback_data="gd:menu")]])
    try:
        if act == "menu":
            FORT_WAIT.pop(uid, None)
            await cq.answer()
            await fort_show(cq, fort_menu_text(), fort_menu_kb())
            return
        if act == "pickh":
            day = parts[2] if len(parts) > 2 else "today"
            await cq.answer()
            d = fort_parse_day(day)
            head = ("🔮 Гороскоп на сегодня" if day == "today" else "🔮 Гороскоп на " + d.strftime("%d.%m.%Y")) + \
                   "\n\n📅 " + fort_day_label(d) + "\n\nВыбери свой знак зодиака:"
            await fort_show(cq, head, fort_sign_kb("h:" + day))
            return
        if act == "askdate":
            FORT_WAIT[uid] = {"mode": "date", "ts": time.time()}
            await cq.answer()
            await fort_show(cq,
                "📅 На какую дату гадаем?\n\nНапиши дату сообщением: ДД.ММ.ГГГГ — например, 31.12.2026.\n"
                "Можно просто «сегодня» или «завтра».", back_kb)
            return
        if act == "h":
            day = parts[2] if len(parts) > 2 else "today"
            sign = parts[3] if len(parts) > 3 else ""
            if sign not in FORT_SIGN_NAMES:
                await cq.answer("Знак не распознан", show_alert=True)
                return
            if fort_throttled(uid):
                await cq.answer("Секундочку, звёзды ещё считают…", show_alert=True)
                return
            await cq.answer()
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔁 Ещё раз", callback_data="gd:h:" + day + ":" + sign),
                 InlineKeyboardButton(text="♊ Другой знак", callback_data="gd:pickh:" + day)],
                [InlineKeyboardButton(text="◀ В меню", callback_data="gd:menu")],
            ])
            await fort_answer(cq, "🔮 Звёзды считают гороскоп для «" + FORT_SIGN_NAMES[sign] + "»…",
                              lambda: fort_horoscope(sign, day), kb)
            return
        if act == "comp":
            await cq.answer()
            await fort_show(cq, "♥️ Совместимость знаков\n\nВыбери первый знак зодиака:", fort_sign_kb("c1"))
            return
        if act == "c1":
            s1 = parts[2] if len(parts) > 2 else ""
            if s1 not in FORT_SIGN_NAMES:
                await cq.answer("Знак не распознан", show_alert=True)
                return
            await cq.answer()
            await fort_show(cq, "♥️ Совместимость знаков\n\nПервый знак: " + FORT_SIGN_NAMES[s1] +
                            "\nТеперь выбери второй:", fort_sign_kb("c2:" + s1))
            return
        if act == "c2":
            s1 = parts[2] if len(parts) > 2 else ""
            s2 = parts[3] if len(parts) > 3 else ""
            if s1 not in FORT_SIGN_NAMES or s2 not in FORT_SIGN_NAMES:
                await cq.answer("Знак не распознан", show_alert=True)
                return
            if fort_throttled(uid):
                await cq.answer("Секундочку, звёзды ещё считают…", show_alert=True)
                return
            await cq.answer()
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔁 Другая пара", callback_data="gd:comp"),
                 InlineKeyboardButton(text="◀ В меню", callback_data="gd:menu")],
            ])
            await fort_answer(cq, "♥️ Сверяем звёзды: " + FORT_SIGN_NAMES[s1] + " и " + FORT_SIGN_NAMES[s2] + "…",
                              lambda: fort_compat(s1, s2), kb)
            return
        if act in FORT_KINDS:
            if fort_throttled(uid):
                await cq.answer("Секундочку, звёзды ещё считают…", show_alert=True)
                return
            await cq.answer()
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔁 Ещё раз", callback_data="gd:" + act),
                 InlineKeyboardButton(text="◀ В меню", callback_data="gd:menu")],
            ])
            pending, fn = FORT_KINDS[act]
            await fort_answer(cq, pending, fn, kb)
            return
        if act == "rand":
            kind = random.choice(list(FORT_KINDS))
            if fort_throttled(uid):
                await cq.answer("Секундочку, звёзды ещё считают…", show_alert=True)
                return
            await cq.answer()
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎲 Ещё случайное", callback_data="gd:rand"),
                 InlineKeyboardButton(text="◀ В меню", callback_data="gd:menu")],
            ])
            pending, fn = FORT_KINDS[kind]
            await fort_answer(cq, pending, fn, kb)
            return
        await cq.answer()
    except Exception as exc:
        logging.error("ошибка callback: %s: %s", type(exc).__name__, str(exc)[:200])
        try:
            await cq.answer("Что-то пошло не так, попробуй ещё раз", show_alert=True)
        except Exception:
            pass


@dp.message(F.text)
async def on_text(message: Message) -> None:
    uid = message.from_user.id if message.from_user else 0
    text = (message.text or "").strip()
    if text.startswith("/"):
        return
    fw = FORT_WAIT.pop(uid, None)
    if fw is not None and time.time() - float(fw.get("ts") or 0) <= FORT_TTL:
        fd, ferr = fort_parse_input(text)
        if fd is None:
            await message.answer(ferr or "Не понял дату.")
            return
        fday = fd.strftime("%d.%m.%Y")
        await message.answer(
            "🔮 Гадание на " + fort_day_label(fd) + "\n\nВыбери свой знак зодиака:",
            reply_markup=fort_sign_kb("h:" + fday),
        )
        return
    await message.answer(fort_menu_text(), reply_markup=fort_menu_kb())


async def main() -> None:
    logging.info("Запуск бота-гадалки…")
    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Магия", web_app=WebAppInfo(url=MINIAPP_URL))
        )
    except Exception as exc:
        logging.error("меню-кнопка: %s: %s", type(exc).__name__, str(exc)[:200])
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Главное меню гадалки"),
            BotCommand(command="help", description="Как пользоваться"),
        ])
    except Exception as exc:
        logging.error("команды: %s: %s", type(exc).__name__, str(exc)[:200])
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

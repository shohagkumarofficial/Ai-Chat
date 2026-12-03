"""রঙিন বাটন: Bot API-র `style` (primary=নীল, success=সবুজ, danger=লাল)।
পুরোনো টেলিগ্রাম ক্লায়েন্টে স্টাইল উপেক্ষিত হয়, ইমোজি তখনও রঙ দেখায়।"""
from aiogram.types import (
    InlineKeyboardButton as IB,
    InlineKeyboardMarkup as IM,
    KeyboardButton as KB,
    ReplyKeyboardMarkup as RM,
)

from . import texts
from .providers import PRESETS

PAGE = 8


def _ib(text, data, style=None):
    kw = {"text": text, "callback_data": data}
    if style:
        kw["style"] = style
    return IB(**kw)


def _kb(text, style=None):
    kw = {"text": text}
    if style:
        kw["style"] = style
    return KB(**kw)


def main_menu():
    return RM(
        keyboard=[
            [_kb(texts.B_ADD, "success"), _kb(texts.B_LIST, "primary")],
            [_kb(texts.B_MODEL, "primary"), _kb(texts.B_NEW, "success")],
            [_kb(texts.B_HELP)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="💬 মেসেজ লিখুন…",
    )


def cancel():
    return IM(inline_keyboard=[[_ib("❌ বাতিল", "x", "danger")]])


def presets():
    rows, row = [], []
    for p in PRESETS:
        row.append(_ib(f"{p['emoji']} {p['name']}", f"pa:{p['key']}", "primary"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([_ib("🛠 কাস্টম প্রোভাইডার", "pa:custom", "success")])
    rows.append([_ib("❌ বাতিল", "x", "danger")])
    return IM(inline_keyboard=rows)


def kinds():
    return IM(
        inline_keyboard=[
            [_ib("🟢 OpenAI-compatible", "ck:openai", "success")],
            [_ib("🟠 Anthropic", "ck:anthropic", "primary")],
            [_ib("🔵 Gemini", "ck:gemini", "primary")],
            [_ib("❌ বাতিল", "x", "danger")],
        ]
    )


def providers_list(provs, active_id):
    rows = []
    for p in provs:
        on = p["id"] == active_id
        label = f"{'✅ ' if on else ''}{p['emoji']} {p['name']} • {p['model'] or '—'}"
        rows.append([_ib(label[:60], f"pv:{p['id']}", "success" if on else "primary")])
    rows.append([_ib("➕ নতুন প্রোভাইডার", "pn", "success")])
    return IM(inline_keyboard=rows)


def provider_menu(pid, is_active):
    rows = []
    if not is_active:
        rows.append([_ib("▶️ ব্যবহার করুন", f"pu:{pid}", "success")])
    rows.append(
        [_ib("🧠 মডেল বদলান", f"mp:{pid}:0", "primary"), _ib("🔄 রিফ্রেশ", f"mr:{pid}", "primary")]
    )
    rows.append([_ib("🗑 মুছুন", f"pd:{pid}", "danger")])
    rows.append([_ib("⬅️ পিছনে", "pl")])
    return IM(inline_keyboard=rows)


def confirm_delete(pid):
    return IM(
        inline_keyboard=[
            [_ib("✅ হ্যাঁ, মুছুন", f"pdy:{pid}", "danger"), _ib("↩️ না", f"pv:{pid}", "success")]
        ]
    )


def models_kb(pid, models, page, current):
    pages = max(1, (len(models) + PAGE - 1) // PAGE)
    page = min(max(page, 0), pages - 1)
    rows = []
    for i in range(page * PAGE, min(len(models), (page + 1) * PAGE)):
        m = models[i]
        on = m == current
        rows.append([_ib(f"{'✅ ' if on else ''}{m}"[:60], f"m:{pid}:{i}", "success" if on else None)])
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(_ib("◀️", f"mp:{pid}:{page - 1}", "primary"))
        nav.append(_ib(f"{page + 1}/{pages}", "noop"))
        if page < pages - 1:
            nav.append(_ib("▶️", f"mp:{pid}:{page + 1}", "primary"))
        rows.append(nav)
    rows.append(
        [_ib("🔄 রিফ্রেশ", f"mr:{pid}", "primary"), _ib("✍️ নিজে লিখুন", f"mm:{pid}", "success")]
    )
    rows.append([_ib("❌ বন্ধ", "x", "danger")])
    return IM(inline_keyboard=rows), page, pages

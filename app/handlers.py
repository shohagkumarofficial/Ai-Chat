import asyncio
import logging
import time
from urllib.parse import urlparse

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from . import config, db, providers, security, texts
from . import keyboards as kb
from .providers import PRESETS_BY_KEY, ProviderError

log = logging.getLogger(__name__)
router = Router()

MODELS_CACHE: dict[tuple[int, int], list[str]] = {}
LOCKS: dict[int, asyncio.Lock] = {}


class Add(StatesGroup):
    base_url = State()
    api_key = State()
    manual_model = State()


# ------------------------------------------------------------------ হেলপার
async def _edit(c: CallbackQuery, text: str, markup=None):
    try:
        await c.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass


async def _safe_edit(msg: Message, text: str, markup=None):
    try:
        await msg.edit_text(text, reply_markup=markup)
    except TelegramRetryAfter as e:
        await asyncio.sleep(e.retry_after)
    except TelegramBadRequest:
        pass


async def ensure_models(uid: int, pid: int, force: bool = False) -> list[str]:
    key = (uid, pid)
    if force or key not in MODELS_CACHE:
        p = await db.get_provider(uid, pid, decrypt=True)
        try:
            models, base = await providers.list_models(p["kind"], p["base_url"], p["api_key"])
            if base != p["base_url"]:
                await db.update_base_url(uid, pid, base)
        except providers.ModelsUnavailable:
            models = []
        MODELS_CACHE[key] = models
    return MODELS_CACHE[key]


async def render_models(uid: int, p: dict, page: int, header: str | None = None):
    models = MODELS_CACHE.get((uid, p["id"]), [])
    markup, page, pages = kb.models_kb(p["id"], models, page, p["model"])
    head = header or f"{p['emoji']} {p['name']}"
    text = (
        f"{head}\n🧠 বর্তমান মডেল: {p['model'] or 'বাছা হয়নি'}\n\n"
        f"মোট {len(models)} টি মডেল • পেজ {page + 1}/{pages}\nএকটি বেছে নিন 👇"
    )
    if not models:
        text = f"{head}\n\nমডেল লিস্ট পাওয়া যায়নি। '✍️ নিজে লিখুন' চাপুন।"
    return text, markup


def _provider_text(p: dict, active: bool) -> str:
    return (
        f"{p['emoji']} {p['name']}{'  ✅ সক্রিয়' if active else ''}\n"
        f"🔗 {p['base_url']}\n🧩 টাইপ: {p['kind']}\n🧠 মডেল: {p['model'] or 'বাছা হয়নি'}"
    )


# ------------------------------------------------------------------ মেনু
@router.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(texts.WELCOME, reply_markup=kb.main_menu())


@router.message(F.text == texts.B_HELP)
async def help_(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(texts.HELP, reply_markup=kb.main_menu())


@router.message(F.text == texts.B_NEW)
async def new_chat(m: Message, state: FSMContext):
    await state.clear()
    await db.clear_history(m.from_user.id)
    await m.answer("🆕 নতুন চ্যাট শুরু! আগের কথোপকথন মুছে ফেলা হয়েছে।", reply_markup=kb.main_menu())


@router.message(F.text == texts.B_ADD)
async def add_menu(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(texts.PICK_PROVIDER, reply_markup=kb.presets())


@router.message(F.text == texts.B_LIST)
async def list_menu(m: Message, state: FSMContext):
    await state.clear()
    await _send_list(m)


async def _send_list(m: Message):
    uid = m.chat.id
    provs = await db.list_providers(uid)
    if not provs:
        await m.answer("📂 এখনো কোনো প্রোভাইডার নেই।\n" + texts.PICK_PROVIDER, reply_markup=kb.presets())
        return
    active = await db.get_active_id(uid)
    await m.answer(
        f"📂 আপনার প্রোভাইডার ({len(provs)})\n✅ = এখন সক্রিয়",
        reply_markup=kb.providers_list(provs, active),
    )


@router.message(F.text == texts.B_MODEL)
async def model_menu(m: Message, state: FSMContext):
    await state.clear()
    uid = m.from_user.id
    p = await db.get_active(uid, decrypt=False)
    if not p:
        await m.answer(texts.NO_PROVIDER, reply_markup=kb.presets())
        return
    wait = await m.answer("⏳ মডেল লিস্ট আনছি…")
    try:
        await ensure_models(uid, p["id"])
    except ProviderError as e:
        await wait.edit_text(f"❌ {e}")
        return
    text, markup = await render_models(uid, p, 0)
    await wait.edit_text(text, reply_markup=markup)


# ------------------------------------------------------------------ প্রোভাইডার যোগ
@router.callback_query(F.data == "x")
async def cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await _edit(c, texts.CANCELLED)
    await c.answer()


@router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery):
    await c.answer()


@router.callback_query(F.data == "pn")
async def new_provider(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await _edit(c, texts.PICK_PROVIDER, kb.presets())
    await c.answer()


@router.callback_query(F.data.startswith("pa:"))
async def pick_preset(c: CallbackQuery, state: FSMContext):
    key = c.data[3:]
    await state.clear()
    if key == "custom":
        await _edit(c, texts.PICK_KIND, kb.kinds())
        return await c.answer()
    p = PRESETS_BY_KEY.get(key)
    if not p:
        return await c.answer()
    await state.set_state(Add.api_key)
    await state.update_data(name=p["name"], kind=p["kind"], base_url=p["base_url"], emoji=p["emoji"])
    await _edit(
        c,
        f"{p['emoji']} {p['name']}\n\n🔑 এখন আপনার API Key পাঠান।\n(পাঠানোর সাথে সাথে মেসেজটি মুছে ফেলা হবে)",
        kb.cancel(),
    )
    await c.answer()


@router.callback_query(F.data.startswith("ck:"))
async def pick_kind(c: CallbackQuery, state: FSMContext):
    kind = c.data[3:]
    if kind not in ("openai", "anthropic", "gemini"):
        return await c.answer()
    await state.set_state(Add.base_url)
    await state.update_data(kind=kind)
    hint = {
        "openai": "https://api.example.com/v1",
        "anthropic": "https://api.example.com",
        "gemini": "https://generativelanguage.googleapis.com/v1beta",
    }[kind]
    await _edit(c, f"🔗 Base URL পাঠান\n\nউদাহরণ:\n{hint}", kb.cancel())
    await c.answer()


@router.message(Add.base_url, F.text)
async def got_base_url(m: Message, state: FSMContext):
    try:
        url = await security.validate_base_url(m.text)
    except security.UnsafeURL as e:
        await m.answer(f"❌ {e}\n\nআবার পাঠান বা বাতিল করুন।", reply_markup=kb.cancel())
        return
    host = urlparse(url).hostname or "custom"
    await state.update_data(base_url=url, name=host.removeprefix("api.")[:24], emoji="🔷")
    await state.set_state(Add.api_key)
    await m.answer("🔑 এখন API Key পাঠান।\n(পাঠানোর সাথে সাথে মেসেজটি মুছে ফেলা হবে)", reply_markup=kb.cancel())


@router.message(Add.api_key, F.text)
async def got_api_key(m: Message, state: FSMContext):
    key = m.text.strip()
    try:
        await m.delete()
    except TelegramBadRequest:
        pass
    if not key or any(ch.isspace() for ch in key):
        await m.answer("❌ Key সঠিক নয় (স্পেস থাকা যাবে না)। আবার পাঠান।", reply_markup=kb.cancel())
        return
    data = await state.get_data()
    uid = m.from_user.id
    status = await m.answer("⏳ যাচাই করছি ও মডেল আনছি…")
    models, base = [], data["base_url"]
    try:
        models, base = await providers.list_models(data["kind"], data["base_url"], key)
    except providers.ModelsUnavailable:
        pass
    except ProviderError as e:
        await status.edit_text(f"❌ {e}\n\nসঠিক Key আবার পাঠান বা বাতিল করুন।", reply_markup=kb.cancel())
        return
    pid = await db.add_provider(uid, data["name"], data["kind"], base, key, data.get("emoji", "🔷"))
    await db.set_active(uid, pid)
    MODELS_CACHE[(uid, pid)] = models
    p = await db.get_provider(uid, pid)
    if not models:
        await state.set_state(Add.manual_model)
        await state.update_data(pid=pid)
        await status.edit_text(
            "✅ সংযুক্ত হয়েছে!\n⚠️ এই সাইট মডেল লিস্ট দেয় না।\n\n✍️ ব্যবহার করতে চাওয়া মডেলের নাম লিখে পাঠান।",
            reply_markup=kb.cancel(),
        )
        return
    await state.clear()
    text, markup = await render_models(uid, p, 0, header=f"✅ সংযুক্ত! {p['emoji']} {p['name']}")
    await status.edit_text(text, reply_markup=markup)


# ------------------------------------------------------------------ মডেল বাছাই
async def _owned(c: CallbackQuery, pid: int):
    p = await db.get_provider(c.from_user.id, pid)
    if not p:
        await c.answer("প্রোভাইডার পাওয়া যায়নি।", show_alert=True)
    return p


@router.callback_query(F.data.startswith("mp:"))
async def models_page(c: CallbackQuery):
    _, pid, page = c.data.split(":")
    uid, pid = c.from_user.id, int(pid)
    p = await _owned(c, pid)
    if not p:
        return
    try:
        await ensure_models(uid, pid)
    except ProviderError as e:
        return await c.answer(str(e)[:190], show_alert=True)
    text, markup = await render_models(uid, p, int(page))
    await _edit(c, text, markup)
    await c.answer()


@router.callback_query(F.data.startswith("mr:"))
async def models_refresh(c: CallbackQuery):
    uid, pid = c.from_user.id, int(c.data.split(":")[1])
    p = await _owned(c, pid)
    if not p:
        return
    try:
        models = await ensure_models(uid, pid, force=True)
    except ProviderError as e:
        return await c.answer(str(e)[:190], show_alert=True)
    text, markup = await render_models(uid, p, 0)
    await _edit(c, text, markup)
    await c.answer(f"🔄 {len(models)} টি মডেল পাওয়া গেছে")


@router.callback_query(F.data.startswith("m:"))
async def pick_model(c: CallbackQuery):
    _, pid, idx = c.data.split(":")
    uid, pid, idx = c.from_user.id, int(pid), int(idx)
    p = await _owned(c, pid)
    if not p:
        return
    models = MODELS_CACHE.get((uid, pid))
    if not models or idx >= len(models):
        try:
            await ensure_models(uid, pid, force=True)
        except ProviderError as e:
            return await c.answer(str(e)[:190], show_alert=True)
        text, markup = await render_models(uid, p, 0, header="🔄 লিস্ট আপডেট হয়েছে, আবার বাছুন")
        await _edit(c, text, markup)
        return await c.answer()
    model = models[idx]
    await db.set_model(uid, pid, model)
    await db.set_active(uid, pid)
    await _edit(c, f"✅ মডেল সেট হয়েছে\n\n{p['emoji']} {p['name']}\n🧠 {model}\n\nএখন মেসেজ লিখে চ্যাট শুরু করুন 💬")
    await c.answer()


@router.callback_query(F.data.startswith("mm:"))
async def manual_model(c: CallbackQuery, state: FSMContext):
    pid = int(c.data.split(":")[1])
    if not await _owned(c, pid):
        return
    await state.set_state(Add.manual_model)
    await state.update_data(pid=pid)
    await _edit(c, "✍️ মডেলের নাম লিখে পাঠান\n(যেমন: gpt-4o-mini)", kb.cancel())
    await c.answer()


@router.message(Add.manual_model, F.text)
async def got_manual_model(m: Message, state: FSMContext):
    data = await state.get_data()
    uid, pid = m.from_user.id, data.get("pid")
    model = m.text.strip()
    if not pid or not model or len(model) > 120 or any(ch.isspace() for ch in model):
        await m.answer("❌ মডেলের নাম সঠিক নয়। আবার লিখুন।", reply_markup=kb.cancel())
        return
    await db.set_model(uid, pid, model)
    await db.set_active(uid, pid)
    await state.clear()
    await m.answer(f"✅ মডেল সেট: {model}\n\nএখন চ্যাট শুরু করুন 💬", reply_markup=kb.main_menu())


# ------------------------------------------------------------------ প্রোভাইডার ম্যানেজ
@router.callback_query(F.data == "pl")
async def back_to_list(c: CallbackQuery):
    uid = c.from_user.id
    provs = await db.list_providers(uid)
    if not provs:
        await _edit(c, texts.PICK_PROVIDER, kb.presets())
    else:
        await _edit(
            c, f"📂 আপনার প্রোভাইডার ({len(provs)})\n✅ = এখন সক্রিয়",
            kb.providers_list(provs, await db.get_active_id(uid)),
        )
    await c.answer()


@router.callback_query(F.data.startswith("pv:"))
async def provider_open(c: CallbackQuery):
    pid = int(c.data.split(":")[1])
    p = await _owned(c, pid)
    if not p:
        return
    active = await db.get_active_id(c.from_user.id) == pid
    await _edit(c, _provider_text(p, active), kb.provider_menu(pid, active))
    await c.answer()


@router.callback_query(F.data.startswith("pu:"))
async def provider_use(c: CallbackQuery):
    uid, pid = c.from_user.id, int(c.data.split(":")[1])
    p = await _owned(c, pid)
    if not p:
        return
    await db.set_active(uid, pid)
    await _edit(c, _provider_text(p, True), kb.provider_menu(pid, True))
    await c.answer("✅ সক্রিয় করা হয়েছে" + ("" if p["model"] else " — এবার মডেল বাছুন"))


@router.callback_query(F.data.startswith("pd:"))
async def provider_delete_ask(c: CallbackQuery):
    pid = int(c.data.split(":")[1])
    p = await _owned(c, pid)
    if not p:
        return
    await _edit(c, f"🗑 '{p['name']}' মুছে ফেলবেন?\nসংরক্ষিত API Key-ও মুছে যাবে।", kb.confirm_delete(pid))
    await c.answer()


@router.callback_query(F.data.startswith("pdy:"))
async def provider_delete(c: CallbackQuery):
    uid, pid = c.from_user.id, int(c.data.split(":")[1])
    if not await _owned(c, pid):
        return
    await db.delete_provider(uid, pid)
    MODELS_CACHE.pop((uid, pid), None)
    await _edit(c, "🗑 মুছে ফেলা হয়েছে।")
    await c.answer()


# ------------------------------------------------------------------ চ্যাট
@router.message(StateFilter(None), F.text)
async def chat(m: Message):
    uid = m.from_user.id
    lock = LOCKS.setdefault(uid, asyncio.Lock())
    if lock.locked():
        await m.answer("⏳ আগের উত্তর শেষ হওয়া পর্যন্ত একটু অপেক্ষা করুন।")
        return
    async with lock:
        p = await db.get_active(uid)
        if not p:
            await m.answer(texts.NO_PROVIDER, reply_markup=kb.presets())
            return
        if not p["model"]:
            try:
                await ensure_models(uid, p["id"])
            except ProviderError as e:
                await m.answer(f"❌ {e}")
                return
            text, markup = await render_models(uid, p, 0, header="🧠 আগে একটি মডেল বাছুন")
            await m.answer(text, reply_markup=markup)
            return

        await db.add_message(uid, "user", m.text)
        history = await db.get_history(uid, config.HISTORY_LIMIT)
        sent = await m.answer("⏳ ভাবছি…")
        await m.bot.send_chat_action(m.chat.id, "typing")

        buf, shown, last, error = "", "", 0.0, None
        try:
            async for chunk in providers.stream_chat(
                p["kind"], p["base_url"], p["api_key"], p["model"], history, config.SYSTEM_PROMPT
            ):
                buf += chunk
                if time.monotonic() - last >= 1.3 and buf != shown:
                    shown = buf
                    await _safe_edit(sent, buf[:4000] + " ▌")
                    last = time.monotonic()
        except ProviderError as e:
            error = str(e)
        except Exception:
            log.exception("chat failed")
            error = "অপ্রত্যাশিত সমস্যা হয়েছে।"

        if not buf.strip():
            await db.pop_last_user_message(uid)
            await _safe_edit(sent, f"❌ {error or 'প্রোভাইডার খালি উত্তর দিয়েছে।'}")
            return

        await db.add_message(uid, "assistant", buf)
        final = buf + (f"\n\n⚠️ {error}" if error else "")
        chunks = [final[i : i + 4000] for i in range(0, len(final), 4000)]
        await _safe_edit(sent, chunks[0])
        for part in chunks[1:]:
            await m.answer(part)

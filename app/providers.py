"""প্রোভাইডার অ্যাডাপ্টার: OpenAI-compatible, Anthropic, Gemini।"""
import json
from typing import AsyncIterator
from urllib.parse import quote, urlparse

import httpx

from . import security

PRESETS = [
    {"key": "openai", "name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1", "emoji": "🟢"},
    {"key": "anthropic", "name": "Anthropic", "kind": "anthropic", "base_url": "https://api.anthropic.com", "emoji": "🟠"},
    {"key": "gemini", "name": "Gemini", "kind": "gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta", "emoji": "🔵"},
    {"key": "openrouter", "name": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "emoji": "🟣"},
    {"key": "groq", "name": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1", "emoji": "⚡"},
    {"key": "deepseek", "name": "DeepSeek", "kind": "openai", "base_url": "https://api.deepseek.com/v1", "emoji": "🐋"},
    {"key": "together", "name": "Together", "kind": "openai", "base_url": "https://api.together.xyz/v1", "emoji": "🟡"},
    {"key": "mistral", "name": "Mistral", "kind": "openai", "base_url": "https://api.mistral.ai/v1", "emoji": "🔶"},
    {"key": "xai", "name": "xAI", "kind": "openai", "base_url": "https://api.x.ai/v1", "emoji": "⚫"},
]
PRESETS_BY_KEY = {p["key"]: p for p in PRESETS}

TRANSPORT = None  # শুধু টেস্টের জন্য (httpx.MockTransport)


class ProviderError(Exception):
    pass


class ModelsUnavailable(ProviderError):
    """প্রোভাইডার মডেল লিস্ট এন্ডপয়েন্ট দেয় না (404/405)।"""


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(120.0, connect=15.0),
        follow_redirects=False,  # রিডাইরেক্ট দিয়ে SSRF ঠেকাতে
        transport=TRANSPORT,
    )


def _headers(kind: str, key: str) -> dict:
    if kind == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    if kind == "gemini":
        return {"x-goog-api-key": key, "content-type": "application/json"}
    return {"Authorization": f"Bearer {key}", "content-type": "application/json"}


def _http_error(status: int, body: str, key: str) -> ProviderError:
    if status in (401, 403):
        return ProviderError(f"API Key ঠিক নেই বা অনুমতি নেই (HTTP {status})।")
    if status == 429:
        return ProviderError("রেট লিমিট বা কোটা শেষ (429)। একটু পরে চেষ্টা করুন।")
    msg = ""
    try:
        data = json.loads(body)
        err = data.get("error", data) if isinstance(data, dict) else data
        msg = err.get("message", "") if isinstance(err, dict) else str(err)
    except Exception:
        msg = body
    msg = (msg or "").replace(key, "***").strip()[:300]
    if status == 404:
        return ProviderError(f"এন্ডপয়েন্ট বা মডেল পাওয়া যায়নি (404). {msg}".strip())
    return ProviderError(f"প্রোভাইডার এরর {status}: {msg}".strip())


def _net_error(e: Exception) -> ProviderError:
    if isinstance(e, httpx.TimeoutException):
        return ProviderError("টাইমআউট: প্রোভাইডার সাড়া দেয়নি।")
    return ProviderError(f"কানেক্ট করা যায়নি ({type(e).__name__})।")


async def _checked(base_url: str) -> str:
    try:
        return await security.validate_base_url(base_url)
    except security.UnsafeURL as e:
        raise ProviderError(str(e))


def _clean_openai_base(base: str) -> str:
    base = base.rstrip("/")
    for suffix in ("/chat/completions", "/models"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return base


# ---------------------------------------------------------------- মডেল লিস্ট
def _parse_openai_models(data) -> list[str]:
    items = data
    if isinstance(data, dict):
        items = data.get("data") or data.get("models") or []
    ids = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, str):
            ids.append(it)
        elif isinstance(it, dict):
            mid = it.get("id") or it.get("name")
            if mid:
                ids.append(str(mid))
    return sorted(set(ids))


async def list_models(kind: str, base_url: str, key: str) -> tuple[list[str], str]:
    """(মডেলের তালিকা, ঠিক করা base_url) ফেরত দেয়।"""
    base = await _checked(base_url)
    async with _client() as c:
        try:
            if kind == "anthropic":
                base = base[:-3] if base.endswith("/v1") else base
                r = await c.get(base + "/v1/models", params={"limit": 1000}, headers=_headers(kind, key))
                if r.status_code in (404, 405):
                    raise ModelsUnavailable("মডেল লিস্ট পাওয়া যায়নি।")
                if r.status_code >= 400:
                    raise _http_error(r.status_code, r.text, key)
                return sorted({m["id"] for m in r.json().get("data", [])}), base

            if kind == "gemini":
                ids, token = [], None
                for _ in range(5):
                    params = {"pageSize": 1000}
                    if token:
                        params["pageToken"] = token
                    r = await c.get(base + "/models", params=params, headers=_headers(kind, key))
                    if r.status_code in (404, 405):
                        raise ModelsUnavailable("মডেল লিস্ট পাওয়া যায়নি।")
                    if r.status_code >= 400:
                        raise _http_error(r.status_code, r.text, key)
                    data = r.json()
                    for m in data.get("models", []):
                        if "generateContent" in m.get("supportedGenerationMethods", ["generateContent"]):
                            ids.append(m["name"].removeprefix("models/"))
                    token = data.get("nextPageToken")
                    if not token:
                        break
                return sorted(set(ids)), base

            base = _clean_openai_base(base)
            candidates = [base]
            if urlparse(base).path in ("", "/"):
                candidates.append(base + "/v1")
            for i, b in enumerate(candidates):
                r = await c.get(b + "/models", headers=_headers(kind, key))
                if r.status_code in (404, 405):
                    if i < len(candidates) - 1:
                        continue
                    raise ModelsUnavailable("মডেল লিস্ট পাওয়া যায়নি।")
                if r.status_code >= 400:
                    raise _http_error(r.status_code, r.text, key)
                return _parse_openai_models(r.json()), b
        except httpx.HTTPError as e:
            raise _net_error(e)
        except (ValueError, KeyError, TypeError):
            raise ProviderError("প্রোভাইডারের রেসপন্স বোঝা যায়নি। Base URL ঠিক আছে কি?")
    raise ProviderError("মডেল লিস্ট আনা যায়নি।")


# ---------------------------------------------------------------- চ্যাট
def _normalize(messages: list[dict]) -> list[dict]:
    """একই রোলের পরপর মেসেজ জোড়া লাগায় এবং প্রথমে user নিশ্চিত করে।"""
    out: list[dict] = []
    for m in messages:
        if out and out[-1]["role"] == m["role"]:
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + "\n\n" + m["content"]}
        else:
            out.append(dict(m))
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


async def _sse(client, url, kind, key, body, params=None) -> AsyncIterator[str]:
    try:
        async with client.stream("POST", url, headers=_headers(kind, key), json=body, params=params) as r:
            if r.status_code >= 400:
                raw = (await r.aread()).decode("utf-8", "replace")
                raise _http_error(r.status_code, raw, key)
            async for line in r.aiter_lines():
                if line.startswith("data:"):
                    d = line[5:].strip()
                    if d:
                        yield d
    except httpx.HTTPError as e:
        raise _net_error(e)


async def stream_chat(kind, base_url, key, model, messages, system) -> AsyncIterator[str]:
    base = await _checked(base_url)
    msgs = _normalize(messages)
    async with _client() as c:
        if kind == "anthropic":
            base = base[:-3] if base.endswith("/v1") else base
            body = {"model": model, "max_tokens": 4096, "system": system, "messages": msgs, "stream": True}
            async for d in _sse(c, base + "/v1/messages", kind, key, body):
                try:
                    obj = json.loads(d)
                except ValueError:
                    continue
                if obj.get("type") == "error":
                    raise ProviderError((obj.get("error") or {}).get("message", "অজানা এরর"))
                if obj.get("type") == "content_block_delta":
                    t = (obj.get("delta") or {}).get("text")
                    if t:
                        yield t

        elif kind == "gemini":
            body = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [
                    {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
                    for m in msgs
                ],
            }
            url = f"{base}/models/{quote(model, safe='')}:streamGenerateContent"
            async for d in _sse(c, url, kind, key, body, params={"alt": "sse"}):
                try:
                    obj = json.loads(d)
                except ValueError:
                    continue
                if "error" in obj:
                    raise ProviderError(str((obj["error"] or {}).get("message", "অজানা এরর")))
                block = (obj.get("promptFeedback") or {}).get("blockReason")
                if block:
                    raise ProviderError(f"প্রম্পট ব্লক হয়েছে: {block}")
                for cand in obj.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        if part.get("text"):
                            yield part["text"]

        else:
            url = _clean_openai_base(base) + "/chat/completions"
            body = {
                "model": model,
                "messages": [{"role": "system", "content": system}] + msgs,
                "stream": True,
            }
            async for d in _sse(c, url, kind, key, body):
                if d == "[DONE]":
                    break
                try:
                    obj = json.loads(d)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("error"):
                    err = obj["error"]
                    raise ProviderError(str(err.get("message", err) if isinstance(err, dict) else err))
                for ch in (obj.get("choices") or []) if isinstance(obj, dict) else []:
                    t = (ch.get("delta") or {}).get("content")
                    if t:
                        yield t

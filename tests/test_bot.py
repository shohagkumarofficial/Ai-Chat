import asyncio
import json
import os
import sys
import tempfile

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
_tmp = tempfile.mkdtemp()
os.environ["DATA_DIR"] = _tmp
os.environ["DB_PATH"] = os.path.join(_tmp, "t.db")

from app import db, providers, security  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def sse(*events):
    return ("".join(f"data: {e}\n\n" for e in events)).encode()


async def collect(gen):
    return "".join([x async for x in gen])


def use(handler):
    providers.TRANSPORT = httpx.MockTransport(handler)


@pytest.mark.parametrize(
    "url",
    ["https://127.0.0.1/v1", "https://10.0.0.5", "https://169.254.169.254/latest",
     "http://8.8.8.8", "https://localhost", "https://[::1]/", "https://user:pw@8.8.8.8"],
)
def test_ssrf_blocked(url):
    with pytest.raises(security.UnsafeURL):
        run(security.validate_base_url(url))


def test_public_ip_ok():
    assert run(security.validate_base_url("https://8.8.8.8/v1/")) == "https://8.8.8.8/v1"


def test_openai_models_and_chat():
    def h(req: httpx.Request):
        assert req.headers["authorization"] == "Bearer K"
        if req.url.path == "/models":
            return httpx.Response(404)
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "b"}, {"id": "a"}]})
        if req.url.path == "/v1/chat/completions":
            body = json.loads(req.content)
            assert body["stream"] and body["messages"][0]["role"] == "system"
            return httpx.Response(200, content=sse(
                json.dumps({"choices": [{"delta": {"content": "He"}}]}),
                json.dumps({"choices": [{"delta": {"content": "llo"}}]}), "[DONE]"))
        return httpx.Response(500)

    use(h)
    models, base = run(providers.list_models("openai", "https://8.8.8.8", "K"))
    assert models == ["a", "b"] and base == "https://8.8.8.8/v1"
    out = run(collect(providers.stream_chat("openai", base, "K", "a", [{"role": "user", "content": "hi"}], "sys")))
    assert out == "Hello"


def test_anthropic():
    def h(req):
        assert req.headers["x-api-key"] == "K"
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "claude-x"}]})
        return httpx.Response(200, content=sse(
            json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}})))

    use(h)
    models, base = run(providers.list_models("anthropic", "https://8.8.8.8/v1", "K"))
    assert models == ["claude-x"] and base == "https://8.8.8.8"
    assert run(collect(providers.stream_chat("anthropic", base, "K", "claude-x",
                                             [{"role": "user", "content": "q"}], "s"))) == "Hi"


def test_gemini():
    def h(req):
        assert req.headers["x-goog-api-key"] == "K"
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"models": [
                {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}]})
        assert req.url.path.endswith("/models/gemini-a:streamGenerateContent")
        return httpx.Response(200, content=sse(
            json.dumps({"candidates": [{"content": {"parts": [{"text": "Yo"}]}}]})))

    use(h)
    models, base = run(providers.list_models("gemini", "https://8.8.8.8/v1beta", "K"))
    assert models == ["gemini-a"]
    assert run(collect(providers.stream_chat("gemini", base, "K", "gemini-a",
                                             [{"role": "user", "content": "q"}], "s"))) == "Yo"


def test_errors():
    use(lambda r: httpx.Response(401, json={"error": {"message": "bad"}}))
    with pytest.raises(providers.ProviderError, match="API Key"):
        run(providers.list_models("openai", "https://8.8.8.8/v1", "K"))
    use(lambda r: httpx.Response(404))
    with pytest.raises(providers.ModelsUnavailable):
        run(providers.list_models("openai", "https://8.8.8.8/v1", "K"))


def test_normalize_merges_roles():
    out = providers._normalize([
        {"role": "assistant", "content": "x"}, {"role": "user", "content": "a"},
        {"role": "user", "content": "b"}])
    assert out == [{"role": "user", "content": "a\n\nb"}]


def test_db_roundtrip_and_encryption():
    async def go():
        await db.init()
        pid = await db.add_provider(1, "P", "openai", "https://x", "SECRET", "🟢")
        raw = await db.get_provider(1, pid)
        assert "api_key" not in raw
        assert (await db.get_provider(2, pid)) is None  # অন্য ইউজার দেখতে পারবে না
        await db.set_active(1, pid)
        assert (await db.get_active(1))["api_key"] == "SECRET"
        await db.add_message(1, "user", "hi")
        await db.pop_last_user_message(1)
        assert await db.get_history(1, 10) == []
        await db.delete_provider(1, pid)
        assert await db.get_active(1) is None

    run(go())


def test_keyboards_serialize_style():
    from app import keyboards as kb

    d = kb.main_menu().model_dump(exclude_none=True)
    assert d["keyboard"][0][0]["style"] == "success"
    d = kb.presets().model_dump(exclude_none=True)
    assert d["inline_keyboard"][0][0]["style"] == "primary"

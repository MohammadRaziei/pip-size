"""PyPIClient against a mocked HTTP layer (these tests deliberately do NOT use the fake_pypi fixture)."""

import asyncio

import httpp
import pytest

from pip_size.client import PyPIClient


def test_client_parses_simple_api_and_caches(monkeypatch):
    calls = []

    async def fake_get(self, url, accept):
        calls.append((url, accept))
        return {"files": [
            {"filename": "demo-1.0-py3-none-any.whl", "size": 7, "requires-python": ">=3.8", "yanked": False},
            {"filename": "demo-1.0.tar.gz", "size": 9},
        ]}

    monkeypatch.setattr(PyPIClient, "_get", fake_get)

    async def go():
        client = PyPIClient()
        first = await client.project_files("Demo_Pkg")
        second = await client.project_files("Demo_Pkg")      # served from cache
        return first, second

    first, second = asyncio.run(go())
    assert first == second and first["1.0"][0]["requires_python"] == ">=3.8"
    assert len(calls) == 1
    assert calls[0][0] == "https://pypi.org/simple/demo-pkg/"
    assert calls[0][1] == "application/vnd.pypi.simple.v1+json"


def test_client_release_extracts_requires_dist(monkeypatch):

    async def fake_get(self, url, accept):
        assert url == "https://pypi.org/pypi/demo/1.0/json"
        return {"info": {"requires_dist": ["a>=1", "b"]},
                "urls": [{"filename": "demo-1.0-py3-none-any.whl", "size": 3}]}

    monkeypatch.setattr(PyPIClient, "_get", fake_get)
    data = asyncio.run(PyPIClient(use_cache=False).release("demo", "1.0"))
    assert data["requires_dist"] == ["a>=1", "b"] and data["files"][0]["size"] == 3


# ── the httpp transport layer (`_get`): error mapping and proxy validation ──────────────────────────

class _FakeAsyncClient:
    """Stands in for httpp.AsyncClient; httpp reports network failures as a Response, not an exception."""

    last = None
    reply = None

    def __init__(self, base_url, **options):
        self.base_url, self.options, self.requests = base_url, options, []
        _FakeAsyncClient.last = self

    async def get(self, path, **kwargs):
        self.requests.append((path, kwargs))
        return self.reply

    async def aclose(self):
        pass


def _run_get(monkeypatch, reply, url="https://pypi.org/pypi/demo/1.0/json", proxy=None):
    monkeypatch.setattr(httpp, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(_FakeAsyncClient, "reply", reply)

    async def go():
        async with PyPIClient(proxy=proxy, use_cache=False) as client:
            return await client._get(url, "application/json")

    return asyncio.run(go())


def test_get_returns_json_and_sends_path_and_accept(monkeypatch):
    reply = httpp.Response(200, b'{"info": {"requires_dist": ["a"]}}', [("content-type", "application/json")])
    assert _run_get(monkeypatch, reply) == {"info": {"requires_dist": ["a"]}}
    fake = _FakeAsyncClient.last
    assert fake.base_url == "https://pypi.org"
    assert fake.requests == [("/pypi/demo/1.0/json", {"headers": {"Accept": "application/json"}})]
    assert fake.options["max_connections"] == 10 and fake.options["max_time"] == 30


def test_get_http_error_keeps_the_message_the_resolver_matches_on(monkeypatch):
    with pytest.raises(RuntimeError, match=r"HTTP 404: Not Found"):
        _run_get(monkeypatch, httpp.Response(404, b""))


def test_get_maps_timeout_and_network_errors(monkeypatch):
    with pytest.raises(RuntimeError, match=r"Timeout after 30s"):
        _run_get(monkeypatch, httpp.Response(0, b"", error="timeout", error_message="took too long"))
    with pytest.raises(RuntimeError, match=r"Network error: connection: refused"):
        _run_get(monkeypatch, httpp.Response(0, b"", error="connection", error_message="refused"))


def test_get_rejects_a_body_that_is_not_json(monkeypatch):
    with pytest.raises(RuntimeError, match=r"Invalid JSON"):
        _run_get(monkeypatch, httpp.Response(200, b"<html>captive portal</html>"))


def test_proxy_is_passed_through_and_socks4_is_refused_clearly(monkeypatch):
    reply = httpp.Response(200, b"{}")
    _run_get(monkeypatch, reply, proxy="socks5://host:1080")
    assert _FakeAsyncClient.last.options["proxy"] == "socks5://host:1080"

    # the real httpp.AsyncClient rejects socks4 with ValueError; PyPIClient must turn that into a helpful error
    monkeypatch.undo()

    async def go():
        async with PyPIClient(proxy="socks4://host:1080", use_cache=False):
            pass

    with pytest.raises(RuntimeError, match=r"SOCKS4 is not supported"):
        asyncio.run(go())

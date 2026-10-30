"""The turn-path probes reuse one TLS context instead of building one per httpx.get."""

import ssl

import httpx

from src import llamaswap, model_context
from src.shared_ssl import shared_ssl_context


def test_context_is_built_once_and_is_a_real_ssl_context():
    ctx = shared_ssl_context()
    assert isinstance(ctx, ssl.SSLContext)
    assert shared_ssl_context() is ctx
    assert ctx.verify_mode == ssl.CERT_REQUIRED


def test_model_context_slots_probe_passes_the_shared_context(monkeypatch):
    seen = []

    def fake_get(url, timeout=None, verify=True):
        seen.append(verify)
        request = httpx.Request("GET", url)
        if url.endswith("/slots"):
            return httpx.Response(200, json=[{"n_ctx": 4096}], request=request)
        return httpx.Response(404, request=request)

    monkeypatch.setattr(llamaswap, "_kind_cache", {})
    monkeypatch.setattr(model_context.httpx, "get", fake_get)
    monkeypatch.setattr(llamaswap.httpx, "get", fake_get)
    assert model_context._query_context_length("http://127.0.0.1:18997/v1", "m") == (4096, True)
    assert len(seen) >= 2 and all(v is shared_ssl_context() for v in seen)


def test_llamaswap_probes_pass_the_shared_context(monkeypatch):
    seen = []

    def fake_get(url, timeout=None, verify=True):
        seen.append(verify)
        request = httpx.Request("GET", url)
        return httpx.Response(200, json={"data": [], "running": []}, request=request)

    monkeypatch.setattr(llamaswap, "_state_cache", {})
    monkeypatch.setattr(llamaswap.httpx, "get", fake_get)
    llamaswap._states("http://127.0.0.1:18999")
    assert len(seen) == 2 and all(v is shared_ssl_context() for v in seen)

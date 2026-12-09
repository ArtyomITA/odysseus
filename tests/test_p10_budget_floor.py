"""P10: an agent request must not be cut to ~1100 tokens because the window was not provable at that moment.

Log of 1-7 Dec 2026: llama-swap /props answered 404 (model swapping) so the window read as unknown (0)
while the real window of ``lfm`` is 98,304; the request was cut to 1,200 tokens of input
(``budget=1800, reserve=600``). Two rules close the hole:

* the last window PROVEN for the same endpoint+model is reused when the probe fails (local endpoints too);
* an unknown window never goes below the conservative DEFAULT_BUDGET, even with a small explicit budget.

A small window that really is proven (<= 8192) keeps the old clamp.
"""
import logging

import pytest

import src.model_context as mc
from tests.test_agent_unknown_context_budget import MARKER, _first_request

LOCAL = "http://127.0.0.1:8012/v1"


@pytest.fixture(autouse=True)
def _clean():
    mc._context_cache.clear()
    mc._last_proven.clear()
    yield
    mc._context_cache.clear()
    mc._last_proven.clear()


def _probe(monkeypatch, *answers):
    seq = list(answers)
    monkeypatch.setattr(mc, "_query_context_length", lambda url, model: seq.pop(0))


def test_failed_probe_reuses_last_proven_window_on_a_local_endpoint(monkeypatch):
    _probe(monkeypatch, (98304, True), (mc.DEFAULT_CONTEXT, False))
    assert mc.budget_context_for_model(LOCAL, "lfm") == 98304
    # llama-swap /props 404 while swapping: the bare fallback is not a proof, the earlier one still is
    assert mc.budget_context_for_model(LOCAL, "lfm") == 98304


def test_proven_window_is_per_endpoint_and_model(monkeypatch):
    _probe(monkeypatch, (98304, True), (mc.DEFAULT_CONTEXT, False))
    assert mc.budget_context_for_model(LOCAL, "lfm") == 98304
    assert mc.budget_context_for_model(LOCAL, "other-model") == 0


def test_proven_window_expires_so_a_restart_with_another_window_is_not_trusted_forever(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(mc, "_now", lambda: clock[0])
    _probe(monkeypatch, (98304, True), (mc.DEFAULT_CONTEXT, False))
    assert mc.budget_context_for_model(LOCAL, "lfm") == 98304
    clock[0] += mc.PROVEN_TTL_SECONDS + 1
    assert mc.budget_context_for_model(LOCAL, "lfm") == 0


def test_a_fresh_proof_replaces_the_old_one(monkeypatch):
    _probe(monkeypatch, (98304, True), (32768, True), (mc.DEFAULT_CONTEXT, False))
    assert mc.budget_context_for_model(LOCAL, "lfm") == 98304
    assert mc.budget_context_for_model(LOCAL, "lfm") == 32768
    assert mc.budget_context_for_model(LOCAL, "lfm") == 32768


def _run_with(monkeypatch, tmp_path, window, budget=None):
    """The shared helper stubs get_setting and estimate_tokens; put the real
    estimator back and pin the budget setting AFTER it ran."""
    import src.agent_loop as al
    import tests.test_agent_runtime_context as trc

    original = trc._patch_fake_skills

    def wrapped(mp):
        original(mp)
        mp.setattr(al, "estimate_tokens", mc.estimate_tokens, raising=False)
        if budget is not None:
            mp.setattr(
                al, "get_setting",
                lambda key, default=None: budget if key == "agent_input_token_budget" else default,
                raising=False,
            )

    monkeypatch.setattr(trc, "_patch_fake_skills", wrapped)
    return _first_request(monkeypatch, tmp_path, window)


@pytest.mark.asyncio
async def test_unknown_window_never_below_default_budget_even_with_a_small_explicit_budget(monkeypatch, tmp_path):
    request = await _run_with(monkeypatch, tmp_path, 0, budget=1200)
    assert MARKER in request


@pytest.mark.asyncio
async def test_explicit_small_budget_still_honoured_when_the_window_is_proven(monkeypatch, tmp_path):
    request = await _run_with(monkeypatch, tmp_path, 98304, budget=1200)
    assert MARKER not in request


async def _long_chat_request(monkeypatch, tmp_path, probes):
    """A ~12000-token chat through the real stream_agent_loop with the REAL budget_context_for_model; only the
    probe of the endpoint is scripted (the P10 wiring: failed probe -> last proven window -> 85% budget)."""
    import inspect
    import json

    import src.agent_loop as al
    from tests.test_agent_runtime_context import _patch_fake_skills

    _patch_fake_skills(monkeypatch)
    monkeypatch.setattr(al, "estimate_tokens", mc.estimate_tokens, raising=False)
    monkeypatch.setattr("src.tool_index.get_tool_index", lambda: None)
    seq = list(probes)
    monkeypatch.setattr(mc, "_query_context_length", lambda url, model: seq.pop(0))
    seen = []

    async def provider(candidates, messages, **kwargs):
        url, model, headers = candidates[0][:3]
        request = kwargs["candidate_request_factory"](0, url, model, headers)
        if inspect.isawaitable(request):
            request = await request
        seen.append((request or {}).get("messages", messages))
        yield 'data: ' + json.dumps({"delta": "ok"}) + '\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "stream_llm_with_fallback", provider)
    registry = "".join(
        f"## Project-{n}\nOwner: team {n}. Status: active. Notes: routine maintenance and quarterly review "
        "scheduled for every workstream in this registry.\n\n" for n in range(300)
    ) + f"## Project-Alpha\nAlias: {MARKER}\n"
    history = [
        {"role": "user", "content": "Keep this registry for later:\n\n" + registry},
        {"role": "assistant", "content": "Saved."},
        {"role": "user", "content": "What is the alias of Project-Alpha?"},
    ]
    async for _ in al.stream_agent_loop(LOCAL, "lfm", history, max_rounds=1, workspace=str(tmp_path)):
        pass
    assert seen, "the provider was never called"
    return json.dumps(seen[0])


@pytest.mark.asyncio
async def test_long_chat_survives_a_failed_probe_after_a_proven_window(monkeypatch, tmp_path):
    # first the endpoint proves 98304; then llama-swap swaps the model and the probe fails: the long chat keeps
    # its context (budget from the proven window), it is not cut to the 6000 of an unknown window
    mc._last_proven[(LOCAL, "lfm")] = (98304, mc._now())
    request = await _long_chat_request(monkeypatch, tmp_path, [(mc.DEFAULT_CONTEXT, False)] * 8)
    assert MARKER in request


@pytest.mark.asyncio
async def test_long_chat_is_cut_to_the_default_when_no_window_was_ever_proven(monkeypatch, tmp_path):
    # the other half: with nothing proven the same chat is cut to the conservative 6000 (not to ~1200, not whole);
    # without this the test above would pass for any budget
    request = await _long_chat_request(monkeypatch, tmp_path, [(mc.DEFAULT_CONTEXT, False)] * 8)
    assert MARKER not in request


@pytest.mark.asyncio
async def test_a_cut_logs_the_inputs_that_decided_it(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="src.agent_loop")
    request = await _run_with(monkeypatch, tmp_path, 2048)
    assert MARKER not in request
    cut =[r.getMessage() for r in caplog.records if "soft-trimmed route" in r.getMessage()]
    assert cut, "the cut must be logged"
    for field in ("soft_budget=", "explicit=", "window=", "runtime_window=", "max_tokens=", "input_budget=",
                  "messages="):
        assert field in cut[0], field

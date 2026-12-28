"""The thinking setting reaches DashScope-hosted models in the form Alibaba documents (#137174)."""

from unittest.mock import patch

import pytest

import model_tools  # registers the bundled provider profiles
from agent.reasoning_effort import effort_display_label, session_effort_wire
from agent.transports.chat_completions import ChatCompletionsTransport
from hermes_constants import VALID_REASONING_EFFORTS
from providers import get_provider_profile

OFF = {"enabled": False}


def _level(effort):
    return {"enabled": True, "effort": effort}


def _sent(provider, model, reasoning_config):
    kwargs = ChatCompletionsTransport().build_kwargs(
        model=model, messages=[{"role": "user", "content": "hi"}], tools=None, provider_name=provider,
        provider_profile=get_provider_profile(provider), reasoning_config=reasoning_config)
    return (kwargs.get("extra_body") or {}).get("enable_thinking"), kwargs.get("reasoning_effort")


@pytest.mark.parametrize("model, reasoning_config, sent", [
    ("qwen4-max", OFF, (False, None)),
    ("qwen4-max", {"enabled": True, "effort": "none"}, (False, None)),
    ("qwen4-max", _level("max"), (None, "max")),
    ("qwen3.8-max-0902", _level("ultra"), (None, "max")),  # dated snapshot of a listed model
    ("qwen3.7-plus", _level("high"), (True, None)),  # a switch, no levels
    ("qwen3.7-plus", OFF, (False, None)),
    ("glm-5.3", _level("medium"), (None, "low")),  # accepts low / high / max only
    ("glm-5.3", OFF, (None, None)),  # always thinks: "off" is a request error
    ("qwen3.7-max-2026-05-17", OFF, (None, None)),
    ("qwen3-coder-plus", OFF, (None, None)),  # not a documented thinking model
    ("qwen-plus-2025-04-28", _level("high"), (True, None)),
    ("qwen-plus-2025-01-12", _level("high"), (None, None)),  # a snapshot from before the switch, not listed
    ("MiniMax/MiniMax-M4", _level("low"), (None, "low")),
    ("MiniMax/MiniMax-M4", OFF, (None, None)),
    ("ZHIPU/GLM-5.4", _level("xhigh"), (None, "high")),
    ("ZHIPU/GLM-5.4", OFF, (None, None)),
    ("qwen4-max", None, (None, None)),
])
def test_thinking_setting_follows_the_model(model, reasoning_config, sent):
    for provider in ("alibaba", "alibaba-cn", "alibaba-token-plan", "alibaba-token-plan-cn",
                     "alibaba-coding-plan", "alibaba-coding-plan-cn"):
        assert _sent(provider, model, reasoning_config) == sent


@pytest.mark.parametrize("model", ["glm-5.3", "ZHIPU/GLM-5.4", "kimi-k3.1-pro", "MiniMax/MiniMax-M4", "qwen4-max"])
def test_the_status_names_the_level_that_is_sent(model):
    """``/reasoning`` and the session info name the level in the request, also where the model has fewer levels."""
    for provider in ("alibaba", "dashscope", "alibaba-token-plan-cn", "alibaba-coding-plan"):
        for level in (lv for lv in VALID_REASONING_EFFORTS if lv != "persistent"):  # persistent has its own label
            sent = _sent(provider, model, _level(level))[1]
            assert session_effort_wire(level, provider, model) == sent
            assert effort_display_label(level, provider, model) == (
                level if sent == level else f"{level} (sends {sent} on this route)")


def test_the_status_of_every_other_route_is_unchanged():
    assert effort_display_label("medium", "alibaba", "qwen3.7-plus") == "medium"  # a switch, no levels
    assert effort_display_label("none", "alibaba", "glm-5.3") == "none"
    assert effort_display_label("medium", "openrouter", "glm-5.3") == "medium"
    assert effort_display_label("medium", "alibaba", "glm-5.3", "anthropic_messages") == "medium"
    for name in ("alibaba", "dashscope"):  # with its own endpoint, the name or alias runs as a custom provider
        own = {"providers": {name: {"base_url": "https://relay.example.com/v1"}}}
        with patch("hermes_cli.runtime_provider.load_config", return_value=own):
            assert effort_display_label("medium", name, "glm-5.3") == "medium"

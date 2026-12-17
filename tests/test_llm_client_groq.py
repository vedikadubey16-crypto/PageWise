"""Tests for Groq LLM configuration, timeout handling, rate limits, and retries."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from backend.config import get_settings
from backend.services.llm_client import (
    LLMConfigurationError,
    LLMInvocationError,
    LLMRateLimitError,
    LLMTimeoutError,
    get_chat_llm,
    invoke_llm,
)


def test_get_chat_llm_returns_configured_chat_groq(isolated_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_fake_secret_1234567890")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("LLM_REQUEST_TIMEOUT_SECONDS", "45")
    get_settings.cache_clear()

    llm = get_chat_llm(temperature=0.1)

    assert isinstance(llm, ChatGroq)
    assert llm.model_name == "openai/gpt-oss-120b"
    assert llm.temperature == pytest.approx(0.1)
    assert llm.request_timeout == pytest.approx(45.0)
    assert llm.max_retries == 0


def test_get_chat_llm_rejects_missing_key_and_unsupported_provider(isolated_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "your_groq_api_key_here")
    get_settings.cache_clear()
    with pytest.raises(LLMConfigurationError, match="GROQ_API_KEY"):
        get_chat_llm()

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_fake_secret_1234567890")
    get_settings.cache_clear()
    with pytest.raises(LLMConfigurationError, match="LLM_PROVIDER"):
        get_chat_llm()


def test_invoke_llm_accepts_langchain_messages_and_retries_transient_429_and_timeout(
    isolated_env, monkeypatch
):
    sleeps: list[float] = []
    monkeypatch.setattr("backend.services.llm_client.time.sleep", lambda s: sleeps.append(s))
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "1.0")
    get_settings.cache_clear()

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_429 = httpx.Response(status_code=429, headers={"Retry-After": "2"}, request=req)

    class _Fake429(Exception):
        def __init__(self):
            super().__init__("Error code: 429 - rate_limit_exceeded (tokens per minute)")
            self.status_code = 429
            self.response = resp_429

    class _FlakyLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, messages):
            self.calls += 1
            assert isinstance(messages[0], SystemMessage)
            assert isinstance(messages[1], AIMessage)
            assert isinstance(messages[2], HumanMessage)
            if self.calls == 1:
                raise _Fake429()
            if self.calls == 2:
                raise Exception("504 DEADLINE_EXCEEDED: Request timed out")
            return SimpleNamespace(content="Grounded answer from Groq.")

    llm = _FlakyLLM()
    result = invoke_llm(
        llm,
        [
            SystemMessage(content="System rule"),
            AIMessage(content="Prior reply"),
            HumanMessage(content="User question"),
        ],
        max_retries=2,
    )

    assert result == "Grounded answer from Groq."
    assert llm.calls == 3
    assert 2.0 <= sleeps[0] <= 3.5  # Respected Retry-After + jitter (not fixed)
    assert 2.0 <= sleeps[1] <= 3.5  # Exponential backoff + jitter on second retry


def test_invoke_llm_honors_tpm_reset_headers_over_20s_without_clamping(isolated_env, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("backend.services.llm_client.time.sleep", lambda s: sleeps.append(s))
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "1.0")
    get_settings.cache_clear()

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_tpm = httpx.Response(
        status_code=429,
        headers={
            "x-ratelimit-remaining-tokens": "0",
            "x-ratelimit-reset-tokens": "28.5s",
        },
        request=req,
    )

    class _TPMError(Exception):
        def __init__(self):
            super().__init__("Error code: 429 - rate_limit_exceeded (TPM)")
            self.status_code = 429
            self.response = resp_tpm

    class _RecoveringLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, _messages):
            self.calls += 1
            if self.calls == 1:
                raise _TPMError()
            return SimpleNamespace(content="Recovered after TPM window.")

    llm = _RecoveringLLM()
    res = invoke_llm(llm, [HumanMessage(content="map")], max_retries=1)
    assert res == "Recovered after TPM window."
    assert len(sleeps) >= 1
    assert sleeps[0] >= 28.5  # Honored 28.5s + jitter instead of clamping to fixed 20.00s

    chat_llm = get_chat_llm(max_tokens=1600)
    assert chat_llm.max_tokens == 1600


def test_invoke_llm_stops_after_max_retries_on_timeout(isolated_env, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("backend.services.llm_client.time.sleep", lambda s: sleeps.append(s))
    monkeypatch.setenv("LLM_RETRY_BASE_DELAY_SECONDS", "0.5")
    get_settings.cache_clear()

    class _TimeoutLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, _messages):
            self.calls += 1
            raise TimeoutError("504 DEADLINE_EXCEEDED: Request timed out")

    llm = _TimeoutLLM()
    with pytest.raises(LLMTimeoutError, match="timed out"):
        invoke_llm(llm, [HumanMessage(content="hi")], max_retries=2)

    assert llm.calls == 3
    assert 0.5 <= sleeps[0] <= 0.8
    assert 1.0 <= sleeps[1] <= 1.5
    assert sleeps[1] > sleeps[0]


def test_invoke_llm_fails_fast_on_daily_quota_and_permanent_401_and_redacts_secret(
    isolated_env, monkeypatch
):
    sleeps: list[float] = []
    monkeypatch.setattr("backend.services.llm_client.time.sleep", lambda s: sleeps.append(s))
    secret = "gsk_super_secret_should_never_leak_999"
    monkeypatch.setenv("GROQ_API_KEY", secret)
    get_settings.cache_clear()

    class _DailyLimitLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, _messages):
            self.calls += 1
            raise Exception(
                "Error code: 429 - Rate limit reached for requests per day (RPD): "
                "Please try again in 12m"
            )

    daily_llm = _DailyLimitLLM()
    with pytest.raises(LLMRateLimitError) as daily_exc:
        invoke_llm(daily_llm, [HumanMessage(content="hi")], max_retries=2)

    assert daily_llm.calls == 1  # Fail fast on daily quota — no wasted retries
    assert daily_exc.value.is_daily_limit is True
    assert sleeps == []

    class _UnauthorizedLLM:
        def __init__(self):
            self.calls = 0

        def invoke(self, _messages):
            self.calls += 1
            raise Exception(f"401 Unauthorized: invalid API key {secret}")

    auth_llm = _UnauthorizedLLM()
    with pytest.raises(LLMInvocationError) as exc_info:
        invoke_llm(auth_llm, [HumanMessage(content="hi")], max_retries=2)

    assert auth_llm.calls == 1
    assert sleeps == []
    assert secret not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)

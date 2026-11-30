"""The wrapper is the only place that talks to Claude, so its error handling
is what keeps a bad model response from surfacing as a confusing failure
somewhere downstream. These tests swap in a fake client: no network calls.
"""

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.services import anthropic_client
from app.services.anthropic_client import AIServiceError, structured_completion, text_completion


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def install_fake(monkeypatch, response=None, error=None) -> FakeMessages:
    messages = FakeMessages(response, error)
    monkeypatch.setattr(anthropic_client, "_client", SimpleNamespace(messages=messages))
    return messages


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def tool_block(name, data):
    return SimpleNamespace(type="tool_use", name=name, input=data)


def response(*blocks, stop_reason="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason)


def test_text_completion_joins_text_blocks(monkeypatch):
    install_fake(monkeypatch, response(text_block("Hello"), text_block("world")))
    assert text_completion("sys", "hi") == "Hello\nworld"


def test_text_completion_without_text_raises(monkeypatch):
    install_fake(monkeypatch, response(tool_block("x", {})))
    with pytest.raises(AIServiceError, match="no text"):
        text_completion("sys", "hi")


def test_api_errors_are_wrapped(monkeypatch):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    install_fake(monkeypatch, error=anthropic.APIConnectionError(request=request))
    with pytest.raises(AIServiceError, match="API call failed"):
        text_completion("sys", "hi")


def test_structured_completion_forces_the_tool_and_returns_its_input(monkeypatch):
    fake = install_fake(monkeypatch, response(tool_block("submit_grade", {"score": 80})))
    result = structured_completion("sys", "hi", "submit_grade", "desc", {"type": "object"})

    assert result == {"score": 80}
    assert fake.calls[0]["tool_choice"] == {"type": "tool", "name": "submit_grade"}


def test_truncated_tool_call_is_rejected_instead_of_returning_partial_json(monkeypatch):
    install_fake(monkeypatch, response(tool_block("submit_grade", {}), stop_reason="max_tokens"))
    with pytest.raises(AIServiceError, match="max_tokens"):
        structured_completion("sys", "hi", "submit_grade", "desc", {"type": "object"})


def test_missing_tool_call_raises(monkeypatch):
    install_fake(monkeypatch, response(text_block("I'd rather chat")))
    with pytest.raises(AIServiceError, match="did not include"):
        structured_completion("sys", "hi", "submit_grade", "desc", {"type": "object"})

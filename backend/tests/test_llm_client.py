"""Tests de la capa de proveedores de LLM, sin red.

Groq y Ollama se simulan con un transporte HTTP falso; Anthropic, con un
cliente falso. Lo que importa aquí: que cada esquema sea válido en el modo
estricto de Groq, que solo la falta de disponibilidad pase al siguiente
proveedor y que una salida inválida acabe en AIServiceError (502 en la API).
"""

import importlib
import json
import pkgutil
from types import SimpleNamespace

import anthropic
import httpx
import pytest

import app.services
from app.services import llm_client
from app.services.llm_client import AIServiceError, Provider, parse_chain, strict_schema, structured_completion

SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "number"},
        "errors": {
            "type": "array",
            "items": {"type": "object", "properties": {"excerpt": {"type": "string"}}, "required": ["excerpt"]},
        },
    },
    "required": ["score", "errors"],
}
VALID = {"score": 72, "errors": []}


# --- esquemas en modo estricto ---------------------------------------------------


def _service_schemas():
    for module_info in pkgutil.iter_modules(app.services.__path__):
        module = importlib.import_module(f"app.services.{module_info.name}")
        for name, value in vars(module).items():
            if name.endswith("_SCHEMA") and isinstance(value, dict):
                yield f"{module_info.name}.{name}", value


def _objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            yield node
        for value in node.values():
            yield from _objects(value)
    elif isinstance(node, list):
        for value in node:
            yield from _objects(value)


SERVICE_SCHEMAS = dict(_service_schemas())


def test_service_schemas_are_found():
    assert len(SERVICE_SCHEMAS) >= 15


@pytest.mark.parametrize("name", sorted(SERVICE_SCHEMAS))
def test_service_schema_has_no_optional_fields(name):
    # Groq en modo estricto exige todos los campos en `required`. Si un esquema
    # tuviera opcionales, strict_schema los volvería obligatorios en silencio.
    for obj in _objects(SERVICE_SCHEMAS[name]):
        assert set(obj.get("required", [])) == set(obj["properties"]), name


@pytest.mark.parametrize("name", sorted(SERVICE_SCHEMAS))
def test_strict_version_meets_groq_rules(name):
    strict = strict_schema(SERVICE_SCHEMAS[name])
    for obj in _objects(strict):
        assert obj["additionalProperties"] is False
        assert obj["required"] == list(obj["properties"])


def test_strict_schema_does_not_modify_the_original():
    original = json.loads(json.dumps(SCHEMA))
    strict_schema(SCHEMA)
    assert original == SCHEMA


# --- configuración de la cadena ----------------------------------------------------


def test_parse_chain_uses_default_models_and_explicit_ones(monkeypatch):
    monkeypatch.setattr(llm_client.settings, "groq_model", "groq-default")
    expected = [Provider("groq", "groq-default"), Provider("anthropic", "claude-x")]
    assert parse_chain("groq, anthropic:claude-x") == expected


@pytest.mark.parametrize("spec", ["openai", "", " , "])
def test_parse_chain_rejects_unknown_or_empty(spec):
    with pytest.raises(ValueError):
        parse_chain(spec)


def test_describe_returns_the_first_provider_of_the_tier(monkeypatch):
    monkeypatch.setattr(llm_client.settings, "llm_chain", "groq:model-a,anthropic")
    monkeypatch.setattr(llm_client.settings, "llm_light_chain", "ollama:model-b")
    assert llm_client.describe() == "model-a (groq)"
    assert llm_client.describe("light") == "model-b (ollama)"


# --- simuladores ----------------------------------------------------------------


def groq_reply(content, finish_reason="stop"):
    return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]}


def ollama_reply(content, done_reason="stop"):
    return {"message": {"role": "assistant", "content": content}, "done_reason": done_reason}


def install_http(monkeypatch, groq=(), ollama=()):
    """Cada lista es la secuencia de respuestas de ese proveedor: un código de
    estado (int), una excepción de httpx o un dict con el cuerpo JSON."""
    plans = {"groq": list(groq), "ollama": list(ollama)}
    calls = {"groq": [], "ollama": []}

    def handler(request: httpx.Request) -> httpx.Response:
        name = "groq" if "/chat/completions" in request.url.path else "ollama"
        calls[name].append({"body": json.loads(request.content), "headers": request.headers})
        step = plans[name].pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, int):
            return httpx.Response(step, json={"error": "x"})
        return httpx.Response(200, json=step)

    monkeypatch.setattr(llm_client, "_http", httpx.Client(transport=httpx.MockTransport(handler)))
    return calls


@pytest.fixture
def chain(monkeypatch):
    def set_chain(spec, tier="main"):
        monkeypatch.setattr(llm_client.settings, "llm_chain" if tier == "main" else "llm_light_chain", spec)

    monkeypatch.setattr(llm_client.settings, "groq_api_key", "gsk-test")
    return set_chain


def call(tier="main"):
    return structured_completion("sys", "text", "submit_correction", "desc", SCHEMA, 500, tier=tier)


# --- Groq ------------------------------------------------------------------------


def test_groq_sends_a_strict_schema_and_returns_the_parsed_json(chain, monkeypatch):
    chain("groq:openai/gpt-oss-120b")
    calls = install_http(monkeypatch, groq=[groq_reply(json.dumps(VALID))])

    assert call() == VALID
    sent = calls["groq"][0]
    fmt = sent["body"]["response_format"]["json_schema"]
    assert fmt["strict"] is True and fmt["schema"]["additionalProperties"] is False
    assert sent["headers"]["authorization"] == "Bearer gsk-test"
    assert "tools" not in sent["body"] and "stream" not in sent["body"]


def test_gpt_oss_gets_a_separate_reasoning_budget(chain, monkeypatch):
    chain("groq:openai/gpt-oss-120b")
    monkeypatch.setattr(llm_client.settings, "groq_reasoning_budget", 1000)
    calls = install_http(monkeypatch, groq=[groq_reply(json.dumps(VALID))])

    call()
    body = calls["groq"][0]["body"]
    assert body["max_completion_tokens"] == 500 + 1000
    assert body["include_reasoning"] is False


def test_other_groq_models_get_no_reasoning_params(chain, monkeypatch):
    chain("groq:llama-3.1-8b-instant")
    calls = install_http(monkeypatch, groq=[groq_reply(json.dumps(VALID))])

    call()
    body = calls["groq"][0]["body"]
    assert body["max_completion_tokens"] == 500 and "reasoning_effort" not in body


# --- fallback: solo si el proveedor no está disponible -------------------------------


@pytest.mark.parametrize(
    "failure", [429, 500, 503, httpx.ConnectError("refused"), httpx.ReadTimeout("slow")], ids=str
)
def test_unavailable_provider_falls_back_to_the_next(chain, monkeypatch, failure):
    chain("groq,ollama")
    calls = install_http(monkeypatch, groq=[failure], ollama=[ollama_reply(json.dumps(VALID))])

    assert call() == VALID
    assert len(calls["groq"]) == 1 and len(calls["ollama"]) == 1


def test_all_providers_unavailable_raises_with_every_reason(chain, monkeypatch):
    chain("groq,ollama")
    install_http(monkeypatch, groq=[429], ollama=[httpx.ConnectError("refused")])

    with pytest.raises(AIServiceError, match="Ningún proveedor") as exc:
        call()
    assert "HTTP 429" in str(exc.value) and "ollama serve" in str(exc.value)


def test_rejected_request_does_not_fall_back(chain, monkeypatch):
    chain("groq,ollama")
    calls = install_http(monkeypatch, groq=[400], ollama=[ollama_reply(json.dumps(VALID))])

    with pytest.raises(AIServiceError, match="HTTP 400"):
        call()
    assert calls["ollama"] == []


def test_light_tier_uses_its_own_chain(chain, monkeypatch):
    chain("groq")
    chain("ollama", tier="light")
    calls = install_http(monkeypatch, ollama=[ollama_reply(json.dumps(VALID))])

    assert call(tier="light") == VALID
    assert calls["groq"] == [] and calls["ollama"][0]["body"]["think"] is False


# --- salida inválida: un reintento con el mismo proveedor y después 502 ---------------


def test_invalid_json_is_retried_once_with_the_same_provider(chain, monkeypatch):
    chain("groq,ollama")
    calls = install_http(monkeypatch, groq=[groq_reply("{not json"), groq_reply(json.dumps(VALID))])

    assert call() == VALID
    assert len(calls["groq"]) == 2 and calls["ollama"] == []


@pytest.mark.parametrize("bad", ["{not json", "", "[1, 2]"], ids=["broken", "empty", "not-an-object"])
def test_invalid_output_twice_raises_without_falling_back(chain, monkeypatch, bad):
    chain("groq,ollama")
    calls = install_http(monkeypatch, groq=[groq_reply(bad), groq_reply(bad)], ollama=[ollama_reply(json.dumps(VALID))])

    with pytest.raises(AIServiceError):
        call()
    assert len(calls["groq"]) == 2 and calls["ollama"] == []


def test_truncated_groq_output_raises_without_retry(chain, monkeypatch):
    chain("groq")
    calls = install_http(monkeypatch, groq=[groq_reply('{"score": 7', finish_reason="length")])

    with pytest.raises(AIServiceError, match="límite de tokens"):
        call()
    assert len(calls["groq"]) == 1


def test_truncated_ollama_output_raises(chain, monkeypatch):
    chain("ollama")
    install_http(monkeypatch, ollama=[ollama_reply('{"score"', done_reason="length")])

    with pytest.raises(AIServiceError, match="límite de tokens"):
        call()


# --- Anthropic ------------------------------------------------------------------------


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def install_anthropic(monkeypatch, response=None, error=None) -> FakeMessages:
    messages = FakeMessages(response, error)
    monkeypatch.setattr(llm_client, "_anthropic_client", lambda: SimpleNamespace(messages=messages))
    return messages


def tool_block(name, data):
    return SimpleNamespace(type="tool_use", name=name, input=data)


def anthropic_response(*blocks, stop_reason="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason)


def _anthropic_error(cls, status):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(message="x", response=httpx.Response(status, request=request), body=None)


def test_anthropic_forces_the_tool_and_returns_its_input(chain, monkeypatch):
    chain("anthropic")
    fake = install_anthropic(monkeypatch, anthropic_response(tool_block("submit_correction", VALID)))

    assert call() == VALID
    assert fake.calls[0]["tool_choice"] == {"type": "tool", "name": "submit_correction"}


def test_anthropic_truncated_tool_call_is_rejected(chain, monkeypatch):
    chain("anthropic")
    install_anthropic(monkeypatch, anthropic_response(tool_block("submit_correction", {}), stop_reason="max_tokens"))

    with pytest.raises(AIServiceError, match="límite de tokens"):
        call()


def test_anthropic_without_the_tool_call_raises(chain, monkeypatch):
    chain("anthropic")
    install_anthropic(monkeypatch, anthropic_response(SimpleNamespace(type="text", text="I'd rather chat")))

    with pytest.raises(AIServiceError, match="no devolvió"):
        call()


def test_anthropic_rate_limit_falls_back(chain, monkeypatch):
    chain("anthropic,groq")
    install_anthropic(monkeypatch, error=_anthropic_error(anthropic.RateLimitError, 429))
    install_http(monkeypatch, groq=[groq_reply(json.dumps(VALID))])

    assert call() == VALID


def test_anthropic_bad_request_does_not_fall_back(chain, monkeypatch):
    chain("anthropic,groq")
    install_anthropic(monkeypatch, error=_anthropic_error(anthropic.BadRequestError, 400))
    calls = install_http(monkeypatch, groq=[groq_reply(json.dumps(VALID))])

    with pytest.raises(AIServiceError, match="rechazó"):
        call()
    assert calls["groq"] == []


def test_anthropic_without_api_key_raises_a_clear_error(chain, monkeypatch):
    chain("anthropic")
    monkeypatch.setattr(llm_client.settings, "anthropic_api_key", "")
    llm_client._anthropic_client.cache_clear()

    with pytest.raises(AIServiceError, match="ANTHROPIC_API_KEY"):
        call()
    llm_client._anthropic_client.cache_clear()

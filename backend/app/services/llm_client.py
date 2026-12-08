"""Capa de proveedores de LLM.

Es el único módulo que habla con proveedores de modelos y que toca sus claves.
Los servicios llaman a `structured_completion()` y reciben un dict con la forma
del esquema, sin saber qué proveedor ha respondido.

Proveedores:
- `anthropic`: SDK oficial, con tool use forzado para obtener el JSON.
- `groq`: API compatible con OpenAI, con structured outputs en modo estricto.
- `ollama`: modelo local con la API nativa `/api/chat` y su parámetro `format`.

Hay dos cadenas, configurables por entorno:
- `LLM_CHAIN` (nivel "main"): correcciones y todo lo que el candidato lee y da
  por bueno.
- `LLM_LIGHT_CHAIN` (nivel "light"): contenido de práctica de bajo riesgo y
  mucho volumen (enunciados de repaso, scripts de vocabulario).

Cada cadena es una lista separada por comas de `proveedor` o
`proveedor:modelo`, p. ej. `groq,anthropic` o `groq:llama-3.1-8b-instant`.

Reglas de reintento:
- Si un proveedor no está disponible (429, sin conexión, timeout o 5xx), se
  pasa al siguiente de la cadena.
- Si devuelve JSON inválido, se reintenta una vez con el mismo proveedor. Si
  vuelve a fallar, `AIServiceError`: los routers lo convierten en un 502.
- Cualquier otro error (respuesta cortada, petición rechazada) es
  `AIServiceError` directamente: cambiar de proveedor no lo arreglaría.
"""

import copy
import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

import anthropic
import httpx

from app.core.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

Tier = Literal["main", "light"]
PROVIDERS = ("anthropic", "groq", "ollama")

_TIMEOUT = httpx.Timeout(120.0, connect=10.0)
_http = httpx.Client(timeout=_TIMEOUT)


class AIServiceError(RuntimeError):
    """La llamada al modelo falló o devolvió algo que no se puede usar."""


class ProviderUnavailableError(AIServiceError):
    """429, sin conexión, timeout o 5xx: se prueba el siguiente proveedor."""


class InvalidOutputError(AIServiceError):
    """El modelo devolvió JSON inválido: se reintenta una vez con el mismo."""


@dataclass(frozen=True)
class Provider:
    name: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.model} ({self.name})"


def _default_model(name: str) -> str:
    return {
        "anthropic": settings.anthropic_model,
        "groq": settings.groq_model,
        "ollama": settings.ollama_model,
    }[name]


def parse_chain(spec: str) -> list[Provider]:
    providers = []
    for entry in (part.strip() for part in spec.split(",")):
        if not entry:
            continue
        name, _, model = entry.partition(":")
        if name not in PROVIDERS:
            raise ValueError(f"Proveedor de LLM desconocido: '{name}'. Válidos: {', '.join(PROVIDERS)}")
        providers.append(Provider(name, model or _default_model(name)))
    if not providers:
        raise ValueError("La cadena de proveedores de LLM está vacía")
    return providers


def chain(tier: Tier = "main") -> list[Provider]:
    return parse_chain(settings.llm_chain if tier == "main" else settings.llm_light_chain)


def describe(tier: Tier = "main") -> str:
    """Modelo que responde primero en ese nivel, para mostrarlo en la interfaz."""
    return chain(tier)[0].label


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Adapta un esquema al modo estricto de Groq/OpenAI: cada objeto con
    `additionalProperties: false` y todas sus propiedades en `required`.

    No cambia lo que se pide al modelo porque ningún esquema del proyecto tiene
    campos opcionales (lo comprueba un test). Devuelve una copia.
    """
    out = copy.deepcopy(schema)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(out)
    return out


# --- proveedores -------------------------------------------------------------


@lru_cache
def _anthropic_client() -> anthropic.Anthropic:
    if not settings.anthropic_api_key:
        raise AIServiceError("Falta ANTHROPIC_API_KEY para usar el proveedor 'anthropic'")
    # Sin reintentos del SDK: un 429 pasa enseguida al siguiente proveedor.
    return anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=0)


def _call_anthropic(p: Provider, system, user_content, tool_name, tool_description, schema, max_tokens):
    tool = {"name": tool_name, "description": tool_description, "input_schema": schema}
    try:
        response = _anthropic_client().messages.create(
            model=p.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user_content}],
            tools=[tool],
            tool_choice={"type": "tool", "name": tool_name},
        )
    except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as exc:
        raise ProviderUnavailableError(f"{p.label} no disponible: {exc}") from exc
    except anthropic.APIError as exc:
        raise AIServiceError(f"{p.label} rechazó la petición: {exc}") from exc

    # Una respuesta cortada por max_tokens trae un tool_use con un JSON parcial
    # (a veces {}) que el SDK intenta parsear. Devolverlo daría un KeyError
    # confuso varias llamadas más abajo; aquí se sabe qué ha pasado.
    if response.stop_reason == "max_tokens":
        raise AIServiceError(_truncated(p, max_tokens, tool_name))
    for block in response.content:
        if block.type == "tool_use" and block.name == tool_name:
            return block.input
    raise AIServiceError(f"{p.label} no devolvió la llamada a '{tool_name}'")


def _call_groq(p: Provider, system, user_content, tool_name, tool_description, schema, max_tokens):
    payload: dict[str, Any] = {
        "model": p.model,
        "messages": [
            {"role": "system", "content": f"{system}\n\nTask: {tool_description}"},
            {"role": "user", "content": user_content},
        ],
        "max_completion_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": tool_name, "strict": True, "schema": strict_schema(schema)},
        },
    }
    if p.model.startswith("openai/gpt-oss"):
        # gpt-oss razona antes de responder. El razonamiento no se devuelve y se
        # le da un margen propio para que no se coma la respuesta.
        payload["reasoning_effort"] = settings.groq_reasoning_effort
        payload["include_reasoning"] = False
        payload["max_completion_tokens"] = max_tokens + settings.groq_reasoning_budget

    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    response = _post(p, f"{settings.groq_base_url}/chat/completions", payload, headers)
    choice = response.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise AIServiceError(_truncated(p, max_tokens, tool_name))
    return _parse_json(p, choice["message"].get("content") or "", tool_name)


def _call_ollama(p: Provider, system, user_content, tool_name, tool_description, schema, max_tokens):
    payload = {
        "model": p.model,
        "messages": [
            {"role": "system", "content": f"{system}\n\nTask: {tool_description}"},
            {"role": "user", "content": user_content},
        ],
        "format": schema,
        "stream": False,
        "think": False,  # salida estructurada directa, sin traza de razonamiento
        "options": {"num_predict": max_tokens},
    }
    data = _post(p, f"{settings.ollama_base_url}/api/chat", payload).json()
    # Equivale al stop_reason == "max_tokens" de Anthropic: JSON a medias.
    if data.get("done_reason") == "length":
        raise AIServiceError(_truncated(p, max_tokens, tool_name))
    return _parse_json(p, data.get("message", {}).get("content", ""), tool_name)


_CALLS = {"anthropic": _call_anthropic, "groq": _call_groq, "ollama": _call_ollama}


def _post(p: Provider, url: str, payload: dict, headers: dict | None = None) -> httpx.Response:
    try:
        response = _http.post(url, json=payload, headers=headers or {})
    except httpx.HTTPError as exc:
        hint = " ¿Está Ollama corriendo (`ollama serve`)?" if p.name == "ollama" else ""
        raise ProviderUnavailableError(f"{p.label} no disponible: {exc}.{hint}") from exc
    if response.status_code == 429 or response.status_code >= 500:
        raise ProviderUnavailableError(f"{p.label} no disponible: HTTP {response.status_code}")
    if response.is_error:
        raise AIServiceError(f"{p.label} rechazó la petición: HTTP {response.status_code} {response.text[:200]}")
    return response


def _parse_json(p: Provider, content: str, tool_name: str) -> dict[str, Any]:
    if not content.strip():
        raise InvalidOutputError(f"{p.label} devolvió una respuesta vacía para '{tool_name}'")
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise InvalidOutputError(f"{p.label} devolvió JSON inválido para '{tool_name}': {content[:200]!r}") from exc
    if not isinstance(data, dict):
        raise InvalidOutputError(f"{p.label} devolvió {type(data).__name__} en vez de un objeto para '{tool_name}'")
    return data


def _truncated(p: Provider, max_tokens: int, tool_name: str) -> str:
    return (
        f"La respuesta de {p.label} se cortó por el límite de tokens ({max_tokens}) antes de completar "
        f"'{tool_name}': sube max_tokens o reduce el tamaño del lote."
    )


# --- API pública ---------------------------------------------------------------


def structured_completion(
    system: str,
    user_content: str,
    tool_name: str,
    tool_description: str,
    input_schema: dict[str, Any],
    max_tokens: int = 2000,
    *,
    tier: Tier = "main",
) -> dict[str, Any]:
    """Pide al modelo una respuesta que cumpla `input_schema` y la devuelve como dict.

    Recorre la cadena del nivel `tier` según las reglas del docstring del módulo.
    """
    unavailable = []
    for provider in chain(tier):
        for attempt in (1, 2):
            try:
                return _CALLS[provider.name](
                    provider, system, user_content, tool_name, tool_description, input_schema, max_tokens
                )
            except InvalidOutputError as exc:
                if attempt == 2:
                    raise
                logger.warning("Salida inválida, reintento con el mismo proveedor: %s", exc)
            except ProviderUnavailableError as exc:
                logger.warning("Proveedor no disponible, paso al siguiente: %s", exc)
                unavailable.append(str(exc))
                break
    raise AIServiceError("Ningún proveedor de LLM disponible. " + " | ".join(unavailable))

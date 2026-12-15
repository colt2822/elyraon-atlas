"""Opt-in OpenAI-compatible provider adapter.

Offline unless ATLAS_PROVIDER says otherwise. Only a loopback Ollama-compatible
server or one of the fixed official HTTPS cloud endpoints is ever contacted.
Requests do not follow redirects, never use proxies, are bounded in time and
response size, and every failure is raised as a sanitized ProviderError.

Cloud use needs explicit confirmation, a per-process request budget and, when
pricing is configured, an estimated maximum cost check. A partial pricing
configuration is rejected rather than guessed. No credentials are ever read
from files: each cloud provider reads only its own environment variable.
"""

import json
import os
import threading
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

OFFLINE = "offline"
LOCAL = "local"
DEEPSEEK = "deepseek"
OPENAI = "openai"
OPENROUTER = "openrouter"
GEMINI = "gemini"
ANTHROPIC = "anthropic"

CLOUD = DEEPSEEK
CLOUD_PROVIDERS = (DEEPSEEK, OPENAI, OPENROUTER, GEMINI, ANTHROPIC)
KNOWN_PROVIDERS = (OFFLINE, LOCAL) + CLOUD_PROVIDERS

DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODELS_URL = "https://api.deepseek.com/models"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODELS_URL = "https://api.openai.com/v1/models"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
)
GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/openai/models"
ANTHROPIC_URL = "https://api.anthropic.com/v1/chat/completions"
ANTHROPIC_MODELS_URL = "https://api.anthropic.com/v1/models"
OPENAI_ORIGIN = "https://api.openai.com"
ANTHROPIC_VERSION = "2023-06-01"

# Fixed official endpoints. Not configurable; env only selects a provider.
ENDPOINTS = {
    DEEPSEEK: DEEPSEEK_URL,
    OPENAI: OPENAI_URL,
    OPENROUTER: OPENROUTER_URL,
    GEMINI: GEMINI_URL,
    ANTHROPIC: ANTHROPIC_URL,
}
API_KEY_VARS = {
    DEEPSEEK: "DEEPSEEK_API_KEY",
    OPENAI: "OPENAI_API_KEY",
    OPENROUTER: "OPENROUTER_API_KEY",
    GEMINI: "GEMINI_API_KEY",
    ANTHROPIC: "ANTHROPIC_API_KEY",
}
DEFAULT_MODELS = {
    LOCAL: "atlas-local",
    DEEPSEEK: "deepseek-flash",
    OPENAI: "gpt-4.1-mini",
    OPENROUTER: "openai/gpt-4.1-mini",
    GEMINI: "gemini-2.0-flash",
    ANTHROPIC: "claude-3-5-haiku-latest",
}
LOOPBACK_HOSTS = frozenset(("127.0.0.1", "localhost", "::1"))
TIMEOUT_SECONDS = 100
MAX_RESPONSE_BYTES = 1 << 20
MAX_PROMPT_BYTES = 16384
MAX_OUTPUT_TOKENS = 3500
DEFAULT_CLOUD_REQUESTS = 8
ABSOLUTE_CLOUD_REQUESTS = 32
_CONFIRM_VALUES = frozenset(("1", "yes", "true", "on"))


class ProviderError(OSError):
    """Sanitized provider failure safe to show to callers."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _clean_header_value(value):
    # Defensive: never forward CR/LF from the environment into headers.
    if any(ch in value for ch in "\r\n"):
        raise ProviderError("Provider API key is invalid.")
    return value


def provider_name():
    name = (os.getenv("ATLAS_PROVIDER") or OFFLINE).strip().lower()
    if name not in KNOWN_PROVIDERS:
        raise ProviderError(
            "ATLAS_PROVIDER must be offline, local, or one of: %s."
            % ", ".join(CLOUD_PROVIDERS)
        )
    return name


def local_endpoint():
    """Loopback Ollama chat-completions URL from ATLAS_LOCAL_ENDPOINT or ATLAS_LOCAL_PORT."""
    raw = os.getenv("ATLAS_LOCAL_ENDPOINT")
    if raw:
        url = raw.strip()
    else:
        try:
            port = int(os.getenv("ATLAS_LOCAL_PORT", "8138"))
        except (TypeError, ValueError):
            raise ProviderError("Local provider port is invalid.")
        if not 1 <= port <= 65535:
            raise ProviderError("Local provider port is invalid.")
        url = "http://127.0.0.1:%d/v1/chat/completions" % port
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in LOOPBACK_HOSTS:
        raise ProviderError("Local provider must be a loopback http(s) endpoint.")
    if parts.username or parts.password or parts.fragment:
        raise ProviderError("Local provider endpoint is invalid.")
    return url


def _models_url(url):
    suffix = "/chat/completions"
    if url.endswith(suffix):
        return url[: -len(suffix)] + "/models"
    return url.rstrip("/") + "/models"


def cloud_limit():
    raw = os.getenv("ATLAS_CLOUD_MAX_REQUESTS")
    if not raw:
        return DEFAULT_CLOUD_REQUESTS
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ProviderError("ATLAS_CLOUD_MAX_REQUESTS is invalid.")
    if not 1 <= value <= ABSOLUTE_CLOUD_REQUESTS:
        raise ProviderError(
            "ATLAS_CLOUD_MAX_REQUESTS must be 1-%d." % ABSOLUTE_CLOUD_REQUESTS
        )
    return value


_cloud_lock = threading.Lock()
_cloud_used = 0
ATLAS_MAX_USD_VAR = "ATLAS_MAX_USD"
DEFAULT_USD_LIMIT = 1.0
MAX_COST_UNITS = 10**9


def reset():
    """Reset the in-process cloud budget (also useful for isolated tests)."""
    global _cloud_used
    with _cloud_lock:
        _cloud_used = 0


def _reserve_cloud_request():
    global _cloud_used
    with _cloud_lock:
        if _cloud_used >= cloud_limit():
            raise ProviderError("Cloud request budget exhausted.")
        _cloud_used += 1


def cloud_remaining():
    with _cloud_lock:
        return max(cloud_limit() - _cloud_used, 0)


def cloud_confirmed():
    return (os.getenv("ATLAS_CLOUD_CONFIRM") or "").strip().lower() in _CONFIRM_VALUES


def _price_var(name, provider):
    return "ATLAS_PRICE_%s_%s" % (provider.upper(), name)


def pricing(provider):
    """Return (input, output) dollars per million tokens, at most one of them None.

    Both unset means no cost estimate (requests are still budgeted by count).
    Exactly one set is a partial configuration and is rejected.
    """
    values = []
    for name in ("INPUT", "OUTPUT"):
        raw = os.getenv(_price_var(name, provider))
        if raw is None or not raw.strip():
            values.append(None)
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ProviderError("Provider price setting is invalid.")
        if not value >= 0 or value != value or value == float("inf"):
            raise ProviderError("Provider price setting is invalid.")
        values.append(value)
    if (values[0] is None) != (values[1] is None):
        raise ProviderError(
            "Set both %s and %s, or neither."
            % (_price_var("INPUT", provider), _price_var("OUTPUT", provider))
        )
    return values[0], values[1]


def max_usd():
    raw = os.getenv(ATLAS_MAX_USD_VAR)
    if raw is None or not raw.strip():
        return DEFAULT_USD_LIMIT
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ProviderError("ATLAS_MAX_USD is invalid.")
    if not value > 0 or value != value or value == float("inf"):
        raise ProviderError("ATLAS_MAX_USD must be a positive number.")
    return value


def _cost_units(prompt_bytes, tokens, provider):
    """Conservative integer cost in 1e-9 dollars, or None without prices."""
    price_in, price_out = pricing(provider)
    if price_in is None:
        return None
    # Assume every prompt byte maps to one input token, rounding up everything.
    micro_in = int(price_in * 10**6 + 0.5)
    micro_out = int(price_out * 10**6 + 0.5)
    units = prompt_bytes * micro_in + tokens * micro_out
    if units > MAX_COST_UNITS:
        raise ProviderError("Estimated cost is out of range.")
    return units


def _usd(units):
    if units is None:
        return None
    return round(units / 1e9, 9)


def _cost_cap(prompt_bytes, tokens, name):
    """Return the dollar cap that applies, rejecting unavailable/partial config."""
    limit = max_usd()
    units = _cost_units(prompt_bytes, tokens, name)
    if units is None:
        return limit
    if _usd(units) > limit:
        raise ProviderError(
            "Estimated maximum cost exceeds ATLAS_MAX_USD; raise the cap or lower ATLAS_MAX_TOKENS."
        )
    return limit


def _check_cancel(cancel):
    if cancel is None:
        return
    try:
        stopped = cancel() if callable(cancel) else cancel.is_set()
    except Exception:
        raise ProviderError("Cancellation check failed.") from None
    if stopped:
        raise ProviderError("Request cancelled before send.")


def _limit_tokens(requested=None):
    if requested is None:
        raw = os.getenv("ATLAS_MAX_TOKENS")
        if raw:
            try:
                requested = int(raw)
            except (TypeError, ValueError):
                raise ProviderError("ATLAS_MAX_TOKENS is invalid.")
        else:
            requested = MAX_OUTPUT_TOKENS
    if type(requested) is not int or requested <= 0:
        raise ProviderError("Output token limit must be a positive integer.")
    return min(requested, MAX_OUTPUT_TOKENS)


def _prompt_bytes(prompt):
    if prompt is None:
        return 0
    if not isinstance(prompt, str):
        raise ProviderError("Prompt must be text.")
    size = len(prompt.encode("utf-8"))
    if size > MAX_PROMPT_BYTES:
        raise ProviderError("Prompt exceeds %d bytes." % MAX_PROMPT_BYTES)
    return size


def _model_for(name):
    """Model name; cloud providers require an explicit ATLAS_MODEL."""
    value = (os.getenv("ATLAS_MODEL") or "").strip()
    if value:
        return value
    if name not in (OPENAI, OPENROUTER, GEMINI, ANTHROPIC) and name == DEEPSEEK:
        # Retained offline/DEEPSEEK default documented for backward compatibility.
        return DEFAULT_MODELS[DEEPSEEK]
    if name == LOCAL:
        return DEFAULT_MODELS[LOCAL]
    raise ProviderError("ATLAS_MODEL must be set explicitly for cloud providers.")


def _cloud_model(name):
    return _model_for(name)


def _api_key(name):
    raw = (os.getenv(API_KEY_VARS[name]) or "").strip()
    if not raw:
        raise ProviderError("%s is not set." % API_KEY_VARS[name])
    return _clean_header_value(raw)


def _headers(name):
    if name == LOCAL:
        return {"Content-Type": "application/json"}
    key = _api_key(name)
    if name == ANTHROPIC:
        return {
            "Authorization": "Bearer " + key,
            "anthropic-version": ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }
    headers = {
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
    }
    if name == OPENROUTER:
        headers["X-Title"] = "ATLAS"
    return headers


def _body(name, model, prompt, tokens):
    body = dict(
        model=model,
        messages=[dict(role="user", content=prompt)],
        max_tokens=tokens,
    )
    if name == DEEPSEEK:
        # DeepSeek-specific flag; never sent to any other provider.
        body["thinking"] = {"type": "disabled"}
    return body


def preview(prompt=None, max_tokens=None, provider=None, cancel=None):
    """Describe the next call without sending it or exposing secrets."""
    _check_cancel(cancel)
    name = provider_name() if provider is None else str(provider).strip().lower()
    if name not in KNOWN_PROVIDERS:
        raise ProviderError("Unknown provider.")
    size = _prompt_bytes(prompt)
    tokens = _limit_tokens(max_tokens)
    if name == OFFLINE:
        model = os.getenv("ATLAS_MODEL") or ""
    elif name == LOCAL:
        model = _model_for(LOCAL)
    else:
        model = _model_for(name)
    cloud = name != LOCAL and name != OFFLINE
    units = _cost_units(size, tokens, name) if cloud else None
    info = dict(
        provider=name,
        enabled=name != OFFLINE,
        local=name == LOCAL,
        cloud=cloud,
        endpoint=None,
        model=model,
        prompt_bytes=size,
        max_prompt_bytes=MAX_PROMPT_BYTES,
        max_output_tokens=tokens,
        token_cap=MAX_OUTPUT_TOKENS,
        timeout_seconds=TIMEOUT_SECONDS,
        max_response_bytes=MAX_RESPONSE_BYTES,
        cloud_confirmed=cloud_confirmed(),
        cloud_api_key_present=bool(
            cloud and (os.getenv(API_KEY_VARS[name]) or "").strip()
        ),
        cloud_requests_remaining=cloud_remaining(),
        cloud_requests_limit=cloud_limit(),
        max_usd=max_usd(),
        cost_cap=_usd(units) if units is not None else None,
        budget_enforced=True,
        secrets_included=False,
    )
    if name == LOCAL:
        info["endpoint"] = local_endpoint()
    elif cloud:
        info["endpoint"] = ENDPOINTS[name]
    else:
        info["cost_cap"] = None
    return info


def _request_plan(prompt, max_tokens):
    name = provider_name()
    if name == OFFLINE:
        raise ProviderError("Provider is offline. Set ATLAS_PROVIDER to local or a cloud provider.")
    tokens = _limit_tokens(max_tokens)
    size = _prompt_bytes(prompt)
    if name == LOCAL:
        endpoint = local_endpoint()
        headers = _headers(LOCAL)
        model = _model_for(LOCAL)
        cloud = False
    else:
        if not cloud_confirmed():
            raise ProviderError("Cloud provider requires ATLAS_CLOUD_CONFIRM=1.")
        headers = _headers(name)
        endpoint = ENDPOINTS[name]
        model = _cloud_model(name)
        cloud = True
    # Enforce budget and any estimated cost cap before any socket is opened,
    # including for a models listing where the prompt is None.
    _cost_cap(size, tokens, name)
    if prompt is None:
        url = _models_url(endpoint)
        data = None
    else:
        url = endpoint
        data = json.dumps(_body(name, model, prompt, tokens)).encode()
    return url, data, headers, cloud


def call(prompt=None, max_tokens=None, cancel=None):
    """Send one request. Raises ProviderError on every failure; no fallback."""
    url, data, headers, cloud = _request_plan(prompt, max_tokens)
    _check_cancel(cancel)
    if cloud:
        _reserve_cloud_request()
    req = Request(url, data, headers)
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except ProviderError:
        raise
    except Exception:
        raise ProviderError("Provider request failed.") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ProviderError("Provider response is too large.")
    try:
        result = json.loads(raw)
        if data is None:
            return [str(item["id"]) for item in result["data"]]
        content = result["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise ProviderError("Provider response is invalid.") from None
    if not isinstance(content, str):
        raise ProviderError("Provider response is invalid.")
    return content

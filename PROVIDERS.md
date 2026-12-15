# ATLAS provider adapter

## Use an existing chat subscription

**Solar System.** Load a route in [Solar](http://127.0.0.1:8137/solar). Under **Ask your AI**, inspect the prompt and copy it to the chat you already use. The comparison includes mission numbers and anonymous custom crew roles. The chat receives what you paste. Its advice cannot edit the plan.

**Discovery.** Run an experiment with **Compare a model** unchecked. In [Discovery](http://127.0.0.1:8137/discovery), choose **Prepare prompt** and copy it into your chat. Paste the returned JSON into ATLAS and select **Score shortlist locally**. ATLAS uses the original training data and withholds the test values from the prompt. It scores three candidate expressions, saves a linked record and preserves the original. The assistant name is self-reported. Anyone who can see the original run can inspect the answers, so this workflow cannot establish a blinded benchmark.

Astra, Fable, Neon and Other are labels for this manual workflow. ATLAS does not log in to those services, access browser sessions or verify plan entitlements. Both workflows operate with the ATLAS provider set to offline.

## Connect a desktop assistant to an exported Solar plan

For a client that can launch a local MCP server over stdio, export a verified scenario in Solar. Configure **node** as the command, then give it two separate arguments in this order.

1. The absolute path to `tools/atlas-mcp.cjs` in this checkout.
2. The absolute path to the exported scenario JSON. Use a regular file up to 2 MiB.

For example, ask your assistant to use `atlas_summary` and compare route zero at its saved cargo mass and again at 500 kg. The `atlas_compare` tool takes a zero-based `routeIndex` and optional `cargoKg`. It runs the same mass calculation as the workbench. The file is loaded once at startup. Restart the connector after exporting an updated plan.

This connector exposes counts, a digest and numeric comparisons for the chosen file. It cannot change the plan or select another file through a tool call. Your assistant may share tool outputs with its own provider. Check the client's privacy settings and usage terms before connecting it. The local tests exercise the protocol with a simulated client. Individual subscription clients still need compatibility testing.

## Direct requests from ATLAS

`atlas/provider.py` is the only place ATLAS sends prompts to a model. It is
**offline by default**: with no configuration, `provider.call()` raises a
sanitized `ProviderError` and no socket is opened. There is no fallback
between providers.

The existing call sites are unchanged:

- `atlas/research.py` calls `call(prompt)` for its shortlist proposals; the
  existing error handling catches `ProviderError` because it subclasses
  `OSError`.
- `atlas/server.py` `explain()` (the `/ask` route) calls
  `call(prompt, max_tokens=180)`.

## Configuration

| Variable | Meaning |
| --- | --- |
| `ATLAS_PROVIDER` | `offline` (default), `local`, or `deepseek`. Anything else is rejected. |
| `ATLAS_LOCAL_PORT` | Loopback port for `local`, default `8138`, URL `http://127.0.0.1:<port>/v1/chat/completions`. |
| `ATLAS_LOCAL_ENDPOINT` | Full loopback URL for `local`; overrides the port. Host must be `127.0.0.1`, `localhost`, or `::1`. |
| `ATLAS_MODEL` | Model name sent in the request body; defaults to `atlas-local` or `deepseek-flash`. |
| `ATLAS_MAX_TOKENS` | Requested output tokens; clamped to the hard cap of 3500, must be positive. |
| `ATLAS_CLOUD_CONFIRM` | Explicit cloud opt-in. Only `1`, `yes`, `true`, or `on` enable it. |
| `ATLAS_CLOUD_MAX_REQUESTS` | Hard in-process cloud request budget, integer 1-32, default 8. |
| `DEEPSEEK_API_KEY` | Cloud credential. Read only from the environment; never from files. |

### Local

```sh
ATLAS_PROVIDER=local ATLAS_LOCAL_PORT=8138 .venv/bin/python -m atlas.server
```

The local request carries only `Content-Type`; it never includes
`Authorization` or `DEEPSEEK_API_KEY`, even when that key is set. The
endpoint must be loopback and may not embed credentials.

### DeepSeek cloud

```sh
ATLAS_PROVIDER=deepseek ATLAS_CLOUD_CONFIRM=1 \
DEEPSEEK_API_KEY=... .venv/bin/python -m atlas.server
```

The cloud endpoint is the fixed HTTPS URL
`https://api.deepseek.com/chat/completions` (models listing uses
`https://api.deepseek.com/models`). It is not configurable. Cloud calls
require both explicit confirmation and an explicitly exported API key. The
adapter never reads `.env`, home directories, profiles, or any other file.

The budget is reserved atomically under a lock immediately before the send.
It is per process, counts every cloud attempt (successful or not), resets on
restart via `provider.reset()`, and is shared by all threads. `ATLAS_CLOUD_CONFIRM`
must be re-supplied on each start; it is a confirmation, not a persistent
grant.

## Preview and cancellation

```python
from atlas import provider

info = provider.preview("prompt text")      # no request is sent
provider.call("prompt text", cancel=stop)   # threading.Event or callable
```

`preview()` returns the provider, endpoint, model, prompt size, token and
response caps, timeout, cloud confirmation state, key presence (boolean
only), and remaining cloud budget. It never contains the API key, an
`Authorization` header, or any other secret. `call(..., cancel=...)` checks
cancellation before the request is opened and before a cloud budget unit is
reserved; cancellation raises a sanitized `ProviderError`.

## Transport safety

- Redirects are refused (`NoRedirect`); a 3xx becomes a sanitized failure.
- Proxies are disabled (`ProxyHandler({})`), including proxy environment
  variables.
- Every request has a 100 second timeout.
- Responses are read with a 1 MiB cap and larger responses are rejected.
- Prompts are capped at 16 KiB (UTF-8) and output tokens at 3500.
- All failures (offline, bad config, timeout, connection error, HTTP error,
  oversized or malformed response, cancellation) raise `ProviderError` with
  a fixed message. Exception text, URLs, keys, and response bodies are never
  echoed to callers or logs.

## Limitations

- No streaming, retries, tool calling, embeddings, or multi-turn state.
- One request per `call`; there is no automatic retry or provider fallback.
- The budget is not persisted or shared across processes, and it is a
  count-based safeguard, not a spending or billing control.
- No proxy support by design; hosts requiring a proxy cannot use this
  adapter.
- The local server is operator-managed: ATLAS only enforces that the URL is
  loopback. The model server's own access controls and resource use are out
  of scope.
- `ATLAS_MODEL` and token limits are advisory to the model server except for
  the enforced prompt, response, timeout, and budget caps.
- Cloud use sends prompt data to DeepSeek; confirmation is required each
  process start, but ATLAS cannot audit what the remote service retains.
- The `/ask` UI does not expose provider selection; configuration is
  environment-only.

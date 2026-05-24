# MiMo Integration — exactly how it's wired in

## Provider connection

The MiMo provider is registered in 9Router as an **OpenAI-compatible** custom provider (since MiMo's Token Plan endpoint speaks the OpenAI `/v1/chat/completions` dialect).

Provider config (sanitized — see [`examples/mimo-provider.example.json`](../examples/mimo-provider.example.json)):

```json
{
  "provider": "mimo",
  "displayName": "Xiaomi MiMo (Token Plan)",
  "providerType": "openai-compatible",
  "baseUrl": "https://token-plan-sgp.xiaomimimo.com/v1",
  "accounts": [
    {
      "label": "primary",
      "apiKey": "tp-***************************************"
    }
  ],
  "models": [
    "mimo-v2.5-pro",
    "mimo-v2.5",
    "mimo-v2-flash",
    "mimo-v2-omni"
  ],
  "headers": {},
  "timeout_ms": 30000,
  "priority": 1
}
```

## How a request flows

A chat completion to MiMo through 9Router:

```
1. Client sends:
   POST http://127.0.0.1:20128/v1/chat/completions
   {
     "model": "primary-with-fallback",
     "messages": [{"role":"user","content":"halo"}],
     "stream": true,
     "max_tokens": 64000
   }

2. 9Router resolves the combo "primary-with-fallback" → first tier is mimo/mimo-v2.5-pro.

3. 9Router constructs the outbound request:
   POST https://token-plan-sgp.xiaomimimo.com/v1/chat/completions
   Authorization: Bearer tp-***
   {
     "model": "mimo-v2.5-pro",
     "messages": [...],
     "stream": true,
     "max_tokens": 64000
   }

4. MiMo streams back Server-Sent Events:
   data: {"choices":[{"delta":{"content":"Halo! "}}]}
   data: {"choices":[{"delta":{"content":"Saya MiMo,"}}]}
   ...
   data: [DONE]

5. 9Router pipes the SSE through to the client unchanged.

6. After the stream closes, 9Router writes an entry to requestDetails with:
   - timestamp
   - model = "mimo-v2.5-pro"
   - status = "success"
   - latency = stream completion time
   - tokens = prompt + completion + (for reasoning model) reasoning
```

## Reasoning model behavior

`mimo-v2.5-pro` is a **reasoning model**, similar in spirit to OpenAI's o1 or DeepSeek-R1. It separates internal "thinking" tokens from response tokens:

```json
{
  "usage": {
    "prompt_tokens": 12,
    "completion_tokens": 94,
    "reasoning_tokens": 61,        // <-- the thinking pass
    "total_tokens": 167
  }
}
```

This has two practical implications:

1. **Token budget needs headroom.** If `max_tokens` is too small, all of it gets spent on reasoning and the user sees an empty `content`. Hermes sets `max_tokens=64000` by default; smaller-budget clients should switch to `mimo-v2-flash` (non-reasoning).
2. **Latency is slightly higher than non-reasoning models** — typically 1.5–3s for a normal-length reply, vs 0.8–1.2s for `mimo-v2-flash`. The trade-off is materially better answers on multi-step questions (planning, code review, analysis).

## Model selection rationale

| Model | When Hermes uses it |
|---|---|
| `mimo-v2.5-pro` | Default for every Telegram message. Reasoning quality matters; Hermes is a persona that argues, plans, and explains. |
| `mimo-v2-flash` | Fast-path for very short replies (`/ping`, `/status` commands) where reasoning is overkill. |
| `mimo-v2-omni` | Reserved for multimodal contexts — e.g. when a user sends an image to Hermes and asks for analysis. Not used in current Telegram traffic. |
| `mimo-v2.5` | Same family as pro but lighter. Currently unused; held in reserve. |

## Multi-account ready

The 9Router provider config supports an `accounts: []` array. To run multiple MiMo accounts in parallel (for higher RPM), simply add more entries:

```json
"accounts": [
  { "label": "account-1", "apiKey": "tp-aaa..." },
  { "label": "account-2", "apiKey": "tp-bbb..." }
]
```

9Router then round-robins calls across the accounts within the same tier. This is already in use for Kiro (2 OAuth accounts) and was prototyped for MiMo when we briefly added a second token. The infrastructure to scale MiMo throughput is in place if higher quotas are granted.

## Local test command

To verify MiMo is reachable through the gateway right now:

```bash
curl -X POST http://127.0.0.1:20128/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "mimo/mimo-v2.5-pro",
    "messages": [{"role":"user","content":"Sebutkan 3 keunggulan MiMo v2.5-pro."}],
    "stream": false,
    "max_tokens": 800
  }' | jq '.choices[0].message.content'
```

Expected: a multi-sentence Indonesian reply listing reasoning capabilities, generous quota, and CJK support.

The same query directly to the upstream:

```bash
curl -X POST https://token-plan-sgp.xiaomimimo.com/v1/chat/completions \
  -H "Authorization: Bearer tp-***" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "mimo-v2.5-pro",
    "messages": [{"role":"user","content":"Sebutkan 3 keunggulan MiMo v2.5-pro."}]
  }'
```

Both should return equivalent payloads. The 9Router-mediated path adds ~0.1ms of localhost hop overhead.

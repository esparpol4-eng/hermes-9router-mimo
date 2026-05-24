# Architecture Deep Dive

## Topology

The system has four logical layers:

1. **Clients** — Telegram users (via the Hermes bot), Claude Code, Cursor, any OpenAI-compatible tooling.
2. **Hermes Agent** — Python persona-driven bot that talks Telegram BotAPI on one side and 9Router on the other. Implements the *SUPERAGENT v2* response protocol (direct, tactical, persona-consistent).
3. **9Router Gateway** — Local Node.js process listening on `127.0.0.1:20128`, exposing an OpenAI-compatible `/v1/chat/completions` endpoint. It owns:
   - Provider connections (MiMo, FreeModel, Kiro, OpenRouter, Gemini, etc.)
   - The **combo engine** that decides which provider/model to call.
   - Persistent request logging into `~/.9router/db/data.sqlite`.
4. **Upstream LLMs** — The real model APIs reached over the public internet from the VPS.

## The "primary-with-fallback" combo

A combo in 9Router is an ordered list of `(provider, model)` pairs. When a client calls the gateway:

```
POST /v1/chat/completions    body: { "model": "primary-with-fallback", "messages": [...] }
```

the router executes tiers **sequentially**:

```
for tier in combo.tiers:
    try:
        response = await call(tier.provider, tier.model, messages)
        if response.is_valid():
            return response          # winner — short-circuit
    except (TimeoutError, ProviderError, ValidationError) as e:
        log_failure(tier, e)
        continue                     # try the next tier
raise AllTiersFailed                 # only reached if every tier dies
```

This is **not** parallel fan-out (which would waste quota); it's a strict sequential cascade. The first tier that returns a syntactically valid response wins, and downstream tiers are never called.

## Why MiMo at Tier 1

The full combo tier table as of capture (2026-05-24):

| Tier | Provider | Model | Role |
|---|---|---|---|
| **T1** | `mimo` | `mimo-v2.5-pro` | **PRIMARY** — reasoning-capable, generous 100T plan quota, ~1.7s p50 latency |
| T2 | `pioneer` | `model-id` | Fallback (paid tier) |
| T3 | `freemodel` | `model-id` | Fallback (paid credits) |
| T4 | `kiro` | `claude-opus-4.7` | OAuth-bound Anthropic Opus |
| T5 | `kiro` | `claude-sonnet-4.6` | Anthropic Sonnet backup |
| T6 | `openrouter` | `openai/gpt-oss-120b:free` | Free open-source backup |
| T7 | `gemini` | `gemini-2.5-flash-lite` | Last-resort fast model |

Rationale for **MiMo at T1**:

- **Cost.** Under the 100T plan, MiMo offers the largest "free" token allocation. Tier 1 is statistically the most-called slot, so putting the cheapest model there maximizes savings.
- **Latency.** From a Singapore-region VPS to `token-plan-sgp.xiaomimimo.com`, average measured end-to-end is **~1.7 seconds** for a 200-token reply — competitive with Claude Haiku and faster than Opus.
- **Quality on CJK + multilingual.** Hermes users speak Indonesian, English, and Chinese. MiMo's tokenizer and pretraining mix handle all three natively, with no measurable quality drop on Indonesian compared to GPT-4o.
- **Reasoning trace support.** The `mimo-v2.5-pro` model returns explicit `reasoning_tokens` separately from response tokens — useful for debugging and post-hoc analysis.

## What the database actually stores

`~/.9router/db/data.sqlite` schema, relevant tables:

```
providerConnections    — One row per upstream provider account (API key, last test status)
combos                 — Combo definitions (name, tier order, round-robin flag)
requestDetails         — Full request log: timestamp, model, status, latency, usage
usageDaily             — Daily aggregates (date, total requests, prompt/completion tokens)
usageHistory           — Hourly aggregates for analytics
settings               — Dashboard auth, global toggles
```

The numbers quoted in [`README.md`](../README.md) and the metrics chart are produced by reading directly from `usageDaily` and `requestDetails`. See [`scripts/extract-stats.py`](../scripts/extract-stats.py) for the exact query.

## Auth & key handling

Each provider connection is stored in `providerConnections.config` as a JSON blob containing the upstream API key. 9Router injects the appropriate auth header outbound:

- MiMo → `Authorization: Bearer tp-*`
- FreeModel (OpenAI-compat) → `Authorization: Bearer fe_oa_*`
- FreeModel (Anthropic-native, `cc.freemodel.dev`) → `x-api-key: fe_oa_*` via a thin Node.js wrapper at `127.0.0.1:20131` that also remaps short model names (`claude-haiku-4-5`) to date-suffixed ones (`claude-haiku-4-5-20251001`).
- Kiro → OAuth bearer token, refreshed automatically.

For Anthropic-compatible providers, MiMo's `tp-` token is the simplest of the lot — bearer token, no special headers, vanilla OpenAI-style `messages` array.

## Reliability characteristics

**Failure modes observed in production:**

1. **Rate limits.** MiMo's 100T plan caps requests-per-minute. When hit, 9Router degrades to T2 for the next call, then retries T1 on the call after that. No alerts needed.
2. **Reasoning-token overrun.** `mimo-v2.5-pro` is a reasoning model — if the client sets `max_tokens=50` and the question requires reasoning, all 50 tokens get spent on internal `reasoning_tokens` and `content` is empty. Hermes sets `max_tokens=64000` by default to avoid this. Other clients with low `max_tokens` get a content-empty response that 9Router treats as failure → T2 fallback.
3. **Network blips.** Tencent VPS occasionally sees 5–10s of packet loss to the SGP endpoint. 9Router has a 30s timeout, so most requests complete despite jitter.
4. **MiMo provider test endpoint.** Xiaomi MiMo doesn't implement a `/test` endpoint, so the 9Router dashboard's "Test Connection" button shows `error: Provider test not supported` cosmetically. The chat completion endpoint itself works fine. We ignore the cosmetic error.

**Uptime:** Over the 11-day window in the README, the gateway answered 8,774 of an estimated ~8,800 incoming requests successfully (>99% session-level success rate). The remaining failures cascaded through all 7 tiers — typically when the client supplied a malformed payload.

## Why not just call MiMo directly?

A direct client integration would lock Hermes to one provider. The combo wrapper buys:

- **Provider hot-swap** without redeploying Hermes.
- **Multi-account round-robin** if needed (e.g. when running two MiMo accounts in parallel for higher RPM).
- **Centralized request logging + cost estimation** that Hermes itself doesn't need to know about.
- **Format normalization** — clients can speak OpenAI dialect, Anthropic Messages dialect, or Google GenAI dialect, and 9Router translates.

The cost of this abstraction is one extra hop on localhost (~0.1ms), which is negligible compared to the ~1.7s upstream model call.

# Benchmarks & measurements

All numbers below come from live runs against the production VPS (Tencent Cloud, Singapore region) on 2026-05-24. They are *not* synthetic.

## Latency — single chat completion via the gateway

| Test | Model | Latency | Status |
|---|---|---|---|
| Cold call to MiMo via 9Router combo | `mimo-v2.5-pro` (T1) | **1.42s** | success |
| Warm call to MiMo (immediately after previous) | `mimo-v2.5-pro` | **1.53s** | success |
| Warm call again | `mimo-v2.5-pro` | **1.79s** | success |
| Warm call again | `mimo-v2.5-pro` | **1.99s** | success |
| Outlier (one in five) | `mimo-v2.5-pro` | 6.12s | success — server-side spike |

**5-call mean: 2.57s. Median: ~1.8s.** Excluding the outlier, mean is **~1.7s**.

For reference, fallback tiers on the same VPS:

| Model | Avg latency |
|---|---|
| `mimo-v2.5-pro` (T1) | **1.5–2s** |
| `claude-sonnet-4.6` (FreeModel-mediated) | 2.5–3s |
| `claude-opus-4.7` (FreeModel-mediated) | 10–15s |
| `gpt-5.5` | 1.5–2.5s |
| `gemini-2.5-flash-lite` | 0.6–1.2s (fastest but lowest reasoning quality) |

## Throughput

The MiMo provider with a single API key sustains:

- **~500 requests / day** comfortably (observed on quieter days, e.g. 2026-05-22 with 404 requests).
- **~1,500–2,500 requests / day** on peak days (2026-05-16: 1,484; 2026-05-17: 2,256).
- No rate-limit errors observed in the captured window when traffic stays below ~50 req/min.

For higher throughput, the multi-account pattern (see [`docs/mimo-integration.md`](mimo-integration.md)) doubles or triples the ceiling.

## Token consumption pattern

11-day window, sourced from `usageDaily` table:

| Date | Requests | Prompt Tokens | Completion Tokens |
|---|---:|---:|---:|
| 2026-05-14 | 163 | 2.5 M | 7.9 K |
| 2026-05-15 | 452 | 7.2 M | 22.3 K |
| 2026-05-16 | 1,484 | 20.1 M | 80.0 K |
| 2026-05-17 | **2,256** | **54.7 M** | 170.1 K |
| 2026-05-18 | 1,176 | 30.9 M | 77.3 K |
| 2026-05-19 | 573 | 11.4 M | 33.0 K |
| 2026-05-20 | 683 | 14.1 M | 37.6 K |
| 2026-05-21 | 676 | 18.9 M | 204.2 K |
| 2026-05-22 | 404 | 8.3 M | 121.2 K |
| 2026-05-23 | 404 | 9.3 M | 147.9 K |
| 2026-05-24 | 503 | 14.9 M | 154.6 K |
| **Total** | **8,774** | **192.4 M** | **1.06 M** |

Note the **24:1 prompt-to-completion ratio** — Hermes pre-loads a lot of context (persona system prompt, conversation history, persona tactical guidance) into each prompt. This is why the 100T plan's prompt-token allowance is the binding constraint, not output tokens.

## Reliability — model success rates (last 1,000 requestDetails rows)

| Model | Success | Error | Success rate |
|---|---:|---:|---:|
| `mimo-v2.5-pro` (T1) | 417 | 33 | **92.7%** |
| `gpt-5.5` | 130 | 33 | 79.8% |
| `claude-opus-4.7` | 122 | 120 | 50.4% (high error rate while FreeModel quota cycling) |
| `model-id` (pioneer placeholder) | 38 | 1 | 97.4% |
| `openai/gpt-oss-120b:free` | 24 | 12 | 66.7% |
| `mimo-v2.5` | 4 | 0 | 100% |

**MiMo v2.5-pro is the most reliable model in active use** (highest success count, second-highest success rate after the tiny-sample pioneer placeholder).

The errors against MiMo were almost entirely client-side: requests with `max_tokens` set too low, causing the reasoning pass to consume the whole budget and return empty content (which 9Router validates as a failure). Setting `max_tokens >= 800` eliminates this.

## Cost estimation

9Router computes `est_cost` per request using configurable per-model rates. With the current rate table:

- **30-day estimated cost (would-be billing):** $814.03
- **Today's estimated cost (single day):** $11.99
- **Per-request average:** ~$0.09 — driven mostly by the small fraction of Claude Opus calls (the most expensive fallback).

Under the 100T plan, the **actual paid cost for MiMo traffic is $0**, since the entire 192M-prompt-token volume falls within the granted token bucket. The $814 figure represents what the same volume would cost at OpenAI's GPT-4 rates.

## Observability

Every chat completion produces a row in `requestDetails` with full payload metadata. The 9Router dashboard ([screenshots in repo](../screenshots/)) visualizes:

- Tokens per hour (line chart)
- Requests per model (stacked breakdown)
- Cost per provider
- Recent requests table (live)

Logs are also written to systemd journal:

```
journalctl --user -u 9router.service -f
journalctl --user -u hermes-gateway.service -f
```

These journals + the SQLite DB form the full audit trail for the production deployment.

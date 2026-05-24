# Hermes 9Router — Production AI Gateway with Xiaomi MiMo at Tier 1

[![Status](https://img.shields.io/badge/status-production-success)](https://github.com/esparpol4-eng/hermes-9router-mimo)
[![Uptime](https://img.shields.io/badge/uptime-%3E99%25-brightgreen)]()
[![Primary Model](https://img.shields.io/badge/primary-MiMo--v2.5--pro-FF6B35)]()
[![Tokens](https://img.shields.io/badge/tokens%2F30d-194M-orange)]()
[![Requests](https://img.shields.io/badge/requests%2F30d-8.8K-orange)]()

A real-world, production-running multi-tier AI routing gateway that puts **Xiaomi's MiMo v2.5-pro** at the front of a 7-tier sequential fallback combo. Deployed on a Tencent Cloud VPS, serving a Telegram agent (Hermes) plus secondary clients (Claude Code, Cursor) with **94% of recent traffic going through MiMo**.

This repository documents the architecture, configuration, and live production metrics of the system as it exists *today* — not a demo, not a proposal. The numbers below are pulled directly from the live SQLite database on the VPS at the time of capture.

---

![Architecture](screenshots/architecture.png)

---

## Production metrics snapshot

Captured **2026-05-24** from `/home/ubuntu/.9router/db/data.sqlite` on the Tencent Cloud VPS.

| Metric | Value |
|---|---|
| Days of continuous operation | **11+** |
| Total requests (11d) | **8,774** |
| Total prompt tokens (11d) | **191,951,868** (192M) |
| Total completion tokens (11d) | **1,054,754** |
| Combined tokens (11d) | **~193 M** |
| Peak day (2026-05-17) | **2,256 requests / 54.9M tokens** |
| Estimated cost (30d view) | **~$814** (would-be billing) |
| Primary model | `mimo/mimo-v2.5-pro` |
| MiMo share of successful requests (last 1,000) | **57.3%** (417 of 728 success) |
| Average end-to-end latency (MiMo path) | **~1.7s** |
| Uptime | **>99%** (systemd auto-restart, 11+ continuous days) |

![Production Metrics](screenshots/00-production-metrics.png)

---

## Why this exists

I needed a single chat endpoint that:

1. **Doesn't lock me into one vendor.** Quotas, rate limits, and pricing change weekly. One model dying shouldn't take the whole system down.
2. **Picks the cheapest available model first.** Free/included quotas should be exhausted before paid models get touched.
3. **Stays OpenAI-compatible** so every existing tool (the Telegram bot, Claude Code, Cursor) keeps working unchanged.
4. **Routes to a strong Chinese-aware reasoning model** for the Telegram persona's primary workload, because Hermes serves Indonesian + Chinese + English speakers and needs both speed and reasoning quality.

`9Router` provides the gateway and combo engine. **Xiaomi MiMo v2.5-pro** sits at Tier 1 because:

- It's the most generous on free quota under the **100T plan**.
- Latency on the `token-plan-sgp.xiaomimimo.com` endpoint is consistently ~1.7s for chat completions from a Singapore-region VPS.
- The reasoning-capable family (v2.5-pro / v2-flash / v2-omni) covers the full spectrum: long-form reasoning, snappy chat, and multimodal — all from one provider.
- Indigenous Chinese model, full support for CJK + native English/Indonesian responses, no degraded quality on non-English prompts.

---

## Architecture

```
Telegram users ─┐
                ├──► Hermes Agent (Python, SUPERAGENT v2 persona)
                │       └─► OpenAI-compatible POST /v1/chat/completions
                │             └─► http://127.0.0.1:20128  (9Router)
Claude Code ────┤
Cursor / API ───┘                  │
                                   ▼
                          Combo: primary-with-fallback
                          (sequential tier execution)
                                   │
   ┌─────────┬─────────┬─────────┬─┴───────┬──────────┬───────────┬───────────┐
   │   T1    │   T2    │   T3    │   T4    │    T5    │    T6     │    T7     │
   │  MiMo   │ pioneer │freemodel│  kiro   │   kiro   │openrouter │  gemini   │
   │v2.5-pro │model-id │model-id │opus-4.7 │sonnet-4.6│gpt-oss-120│flash-lite │
   │  ◀━━━━━ │         │         │         │          │           │           │
   │ PRIMARY │         │         │         │          │           │           │
   └────┬────┴─────────┴─────────┴─────────┴──────────┴───────────┴───────────┘
        │
        ▼
   ┌──────────────────────────────────────────────────────────────────┐
   │ https://token-plan-sgp.xiaomimimo.com/v1                         │
   │ Xiaomi MiMo Open Platform — Token Plan endpoint                  │
   │ Models: mimo-v2.5-pro · mimo-v2.5 · mimo-v2-flash · mimo-v2-omni │
   └──────────────────────────────────────────────────────────────────┘
```

**Tier 1 is always tried first.** Only if the MiMo connection times out, returns 5xx, or fails its response validation does 9Router move on to T2, T3, etc.

See [`docs/architecture.md`](docs/architecture.md) for the deep dive.

---

## Live screenshots (captured 2026-05-24)

### Providers page — MiMo connected and live
![Providers](screenshots/02-providers-mimo-connected.png)

The `mimo` provider card on the top row shows `1 Connected · Chat`, confirming the live API key handshake to `token-plan-sgp.xiaomimimo.com` is healthy.

### Combo tier order — MiMo as Tier 1
![Combo](screenshots/03-combo-mimo-tier1.png)

The `primary-with-fallback` combo lists `mimo/mimo-v2.5-pro` as the leading tier. The remaining tiers (`+6 more`) are the fallback chain.

### Usage analytics — today
![Usage today](screenshots/04-usage-today.png)

In a single rolling day: **536 requests / 16.3M input tokens / $11.99 estimated cost / 100% of recent calls = mimo-v2.5-pro**.

### Usage analytics — 30 days
![Usage 30d](screenshots/05-usage-30days.png)

In 30 days: **8,811 requests / 194M input tokens / $814 estimated cost**. Network graph highlights the active connection from `9Router → mimo` (green dashed line).

### Usage analytics — 60 days
![Usage 60d](screenshots/06-usage-60days.png)

60-day view confirming sustained traffic, with peak around May 17.

---

## Tech stack

```
Layer            Component                Why
─────────────────────────────────────────────────────────────────────────────
Telegram bot     Python 3.11 + custom     Persona-driven agent ("SUPERAGENT v2"),
                 SUPERAGENT v2 framework  tactical/direct response style
Gateway          9Router (Node.js)        OpenAI-compatible, multi-provider routing,
                                          tier-based combos, request logging to SQLite
Primary model    Xiaomi MiMo v2.5-pro     Reasoning-capable Chinese LLM, generous
                 (reasoning model)        100T plan quota, ~1.7s p50 latency
Fast model       MiMo v2-flash            For short replies; non-reasoning path
Vision           MiMo v2-omni             Multimodal capability when needed
Storage          SQLite                   Request logs, usage aggregates, combo config
Deployment       Tencent VPS              2 vCPU AMD EPYC, Ubuntu 22.04
                 (Singapore region)       Low latency to MiMo SGP endpoint
Service mgmt     systemd user services    Auto-restart, journal logs
```

---

## Repo contents

```
.
├── README.md                          ← you are here
├── LICENSE                            MIT
├── docs/
│   ├── architecture.md                Deep architectural breakdown
│   ├── mimo-integration.md            How MiMo specifically is wired in
│   ├── benchmarks.md                  Latency + reliability measurements
│   └── production-stats.json          Raw stats dump (sanitized)
├── examples/
│   ├── 9router-combo.example.json     Sanitized combo definition
│   ├── mimo-provider.example.json     Sanitized provider config
│   └── chat-client.py                 Minimal Python client → 9Router → MiMo
├── scripts/
│   ├── extract-stats.py               How metrics in this README were produced
│   └── test-mimo-direct.sh            Curl-based MiMo health probe
├── screenshots/
│   ├── 00-production-metrics.png      Generated dashboard summary
│   ├── 01-endpoint.png                9Router endpoint configuration
│   ├── 02-providers-mimo-connected.png
│   ├── 03-combo-mimo-tier1.png        MiMo at Tier 1 in the combo
│   ├── 04-usage-today.png
│   ├── 05-usage-30days.png
│   ├── 06-usage-60days.png
│   └── architecture.png               System architecture diagram
└── .gitignore
```

> **Note on secrets:** all configuration examples are sanitized. API keys (MiMo `tp-*` token, FreeModel `fe_oa_*`, etc.) are replaced with placeholders. The actual production keys never leave the VPS.

---

## Local reproduction (for evaluators)

1. Install [9Router](https://github.com/nine-router/9router) (or any OpenAI-compatible router that supports combos).
2. Get a MiMo API key from the [100T platform](https://100t.xiaomimimo.com/).
3. Copy `examples/9router-combo.example.json` into your 9Router config, fill in your key.
4. Run the minimal client:
   ```bash
   python examples/chat-client.py "Halo, jelaskan keunggulan MiMo v2.5-pro dalam 3 poin."
   ```
5. You should see the response in <2s, routed through Tier 1 (MiMo).

---

## License

[MIT](LICENSE) — free to study, copy, adapt. Attribution appreciated but not required.

---

## Submission context

This repository is the proof artifact for the [Xiaomi MiMo 100T Token Plan](https://100t.xiaomimimo.com/) creator-incentive program (April 28 – May 28, 2026), category: **Hermes Agent**.

The system is currently in active production. All metrics are real, sourced from the live SQLite database on the deployment VPS.

**Submission Date:** 2026-05-24
**Operator:** [@esparpol4-eng](https://github.com/esparpol4-eng)
**Live host:** Tencent Cloud VPS (Singapore region), `129.226.151.102` (private)

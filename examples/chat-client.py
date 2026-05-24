"""
Minimal client showing how Hermes (or any tool) talks to the local 9Router
gateway, which transparently routes to MiMo at Tier 1.

The gateway speaks vanilla OpenAI dialect, so any OpenAI SDK works. This
example uses plain requests for transparency.

Usage:
    python examples/chat-client.py "Sebutkan 3 keunggulan MiMo v2.5-pro."

Prereqs:
    - 9Router running on http://127.0.0.1:20128
    - 'primary-with-fallback' combo defined (see examples/9router-combo.example.json)
"""

import argparse
import json
import time

import requests

GATEWAY_URL = "http://127.0.0.1:20128/v1/chat/completions"
COMBO_NAME = "primary-with-fallback"
TIMEOUT_S = 60


def chat(prompt: str, stream: bool = False) -> None:
    payload = {
        "model": COMBO_NAME,
        "messages": [
            {
                "role": "system",
                "content": "You are a concise, technically accurate assistant. Reply in the same language as the user.",
            },
            {"role": "user", "content": prompt},
        ],
        "stream": stream,
        "max_tokens": 4096,
    }

    t0 = time.time()
    r = requests.post(GATEWAY_URL, json=payload, timeout=TIMEOUT_S, stream=stream)
    r.raise_for_status()

    if stream:
        print("--- streaming reply ---")
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            data = line[6:]
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
                delta = chunk["choices"][0].get("delta", {})
                if "content" in delta:
                    print(delta["content"], end="", flush=True)
            except json.JSONDecodeError:
                pass
        print()
    else:
        body = r.json()
        content = body["choices"][0]["message"]["content"]
        model = body.get("model", "unknown")
        usage = body.get("usage", {})
        print(f"--- reply (model: {model}, latency: {time.time() - t0:.2f}s) ---")
        print(content)
        if usage:
            print(f"\n--- usage ---\n{json.dumps(usage, indent=2)}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("prompt", help="The user message to send")
    p.add_argument("--stream", action="store_true", help="Stream the reply")
    args = p.parse_args()
    chat(args.prompt, stream=args.stream)


if __name__ == "__main__":
    main()

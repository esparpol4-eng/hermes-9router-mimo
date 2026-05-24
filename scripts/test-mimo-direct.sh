#!/usr/bin/env bash
# Direct health probe to MiMo via the 9Router gateway.
# Useful for verifying T1 is responsive without bothering the dashboard.
#
# Usage:
#   ./scripts/test-mimo-direct.sh

set -euo pipefail

GATEWAY="${GATEWAY:-http://127.0.0.1:20128}"
MODEL="${MODEL:-mimo/mimo-v2.5-pro}"

echo "Pinging $GATEWAY with model=$MODEL ..."
echo

response=$(curl -sS -X POST "$GATEWAY/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -w "\n--- HTTP %{http_code} | %{time_total}s ---\n" \
  -d "{
    \"model\": \"$MODEL\",
    \"messages\": [
      {\"role\": \"user\", \"content\": \"Halo. Sebutkan 3 keunggulan MiMo v2.5-pro dalam 3 kalimat.\"}
    ],
    \"max_tokens\": 800,
    \"stream\": false
  }")

echo "$response"

if command -v jq >/dev/null 2>&1; then
  echo
  echo "--- parsed reply ---"
  echo "$response" | grep -v '^---' | jq '.choices[0].message.content'
fi

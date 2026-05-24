"""
Reproducibility script — reads the live 9Router SQLite DB and emits the
metrics quoted in the README and benchmarks doc.

Run on the production VPS:
    python3 scripts/extract-stats.py

Output: JSON to stdout, with three sections:
  1. daily — per-day request/token aggregates (from usageDaily)
  2. modelBreakdown — success/error counts per model (from requestDetails)
  3. recentByDay — daily model usage map (from requestDetails)
"""

import json
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path.home() / ".9router" / "db" / "data.sqlite"


def main() -> None:
    if not DB_PATH.exists():
        print(f"ERROR: {DB_PATH} not found. Is 9Router installed?", file=sys.stderr)
        sys.exit(1)

    con = sqlite3.connect(str(DB_PATH))
    cur = con.cursor()

    # 1. Daily aggregates
    daily = []
    for date_key, raw in cur.execute(
        "SELECT dateKey, data FROM usageDaily ORDER BY dateKey ASC"
    ):
        d = json.loads(raw)
        daily.append(
            {
                "date": date_key,
                "requests": d.get("requests", 0),
                "promptTokens": d.get("promptTokens", 0),
                "completionTokens": d.get("completionTokens", 0),
                "totalTokens": d.get("promptTokens", 0) + d.get("completionTokens", 0),
            }
        )

    # 2. Model breakdown (last N requests in requestDetails)
    breakdown = {}
    for model, status, count in cur.execute(
        "SELECT model, status, COUNT(*) FROM requestDetails GROUP BY model, status"
    ):
        breakdown.setdefault(model, {"success": 0, "error": 0})[status] = count

    # 3. Per-day model map
    recent_by_day = {}
    for day, model, count in cur.execute(
        """SELECT substr(timestamp, 1, 10), model, COUNT(*)
           FROM requestDetails
           GROUP BY substr(timestamp, 1, 10), model
           ORDER BY 1 DESC, 3 DESC"""
    ):
        recent_by_day.setdefault(day, {})[model] = count

    con.close()

    out = {
        "capturedAt": "2026-05-24",
        "daily": daily,
        "modelBreakdown": breakdown,
        "recentByDay": recent_by_day,
        "summary": {
            "totalRequests": sum(d["requests"] for d in daily),
            "totalPromptTokens": sum(d["promptTokens"] for d in daily),
            "totalCompletionTokens": sum(d["completionTokens"] for d in daily),
            "peakDay": max(daily, key=lambda x: x["totalTokens"]) if daily else None,
        },
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

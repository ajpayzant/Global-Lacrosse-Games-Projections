"""Men's GLG scores from the PUBLIC PLL schedule page (no API token needed).

The page embeds the schedule as JSON (slugname, eventStatus, period, clock, homeScore, visitorScore, team officialIds).
Writes the same results.csv that scripts/scrape_glg_live.py writes, so glg.live_sync.apply can merge it.

Final: eventStatus 3, or the PLL has not flipped the flag yet but the game is over: 4th quarter or later, clock 0:00
and the scores differ (sixes overtime keeps going until a period ends with a leader, so a tie at 0:00 is not over).

    python -I -m glg.public_results glg_live      # write glg_live/results.csv
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

URL = "https://premierlacrosseleague.com/global-lacrosse-games/schedule?division=mens"
COLS = ["game_number", "slug", "date", "home", "home_id", "away", "away_id", "home_goals", "away_goals",
        "status", "period", "clock"]


def _games(html: str) -> list[dict]:
    t = html.replace('\\"', '"')
    i = t.find('"schedule":{"mens":[')
    if i < 0:
        return []
    j = t.index("[", i)
    depth, k = 0, j
    for k in range(j, len(t)):                      # the matching ']' of the mens array
        c = t[k]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                break
    return json.loads(t[j:k + 1])


def is_final(g: dict) -> bool:
    st, per = g.get("eventStatus"), g.get("period") or 0
    hs, vs = g.get("homeScore"), g.get("visitorScore")
    if st == 3:
        return True
    return (st == 2 and per >= 4 and not g.get("clockMinutes") and not g.get("clockSeconds")
            and hs is not None and vs is not None and hs != vs)


def fetch(timeout=30) -> list[dict]:
    r = requests.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
    r.raise_for_status()
    rows = []
    for g in _games(r.text):
        slug = g.get("slugname", "")
        m = re.search(r"ev-(\d+)$", slug)
        if not m or "women" in slug:
            continue
        h, a = g.get("homeTeam") or {}, g.get("awayTeam") or {}
        started = (g.get("eventStatus") or 0) >= 2 or (g.get("period") or 0) > 0
        start = g.get("startTime")
        rows.append({"game_number": int(m.group(1)), "slug": slug,
                     "date": datetime.fromtimestamp(int(start), tz=timezone.utc).astimezone().strftime("%Y-%m-%d") if start else "",
                     "home": h.get("fullName") or "", "home_id": h.get("officialId") or "",
                     "away": a.get("fullName") or "", "away_id": a.get("officialId") or "",
                     "home_goals": g.get("homeScore") if started else None,
                     "away_goals": g.get("visitorScore") if started else None,
                     "status": 3 if is_final(g) else g.get("eventStatus"), "period": g.get("period"),
                     "clock": f"{g.get('clockMinutes')}:{g.get('clockSeconds')}"})
    return sorted(rows, key=lambda r: r["game_number"])


def write(out_dir="glg_live", merge_api=True) -> list[dict]:
    """Write out_dir/results.csv. If an API scrape already wrote one, API rows win for games it has as final."""
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    rows = fetch()
    p = out / "results.csv"
    if merge_api and p.exists() and p.stat().st_size:
        with open(p, encoding="utf-8") as f:
            api = {int(r["game_number"]): r for r in csv.DictReader(f) if r.get("game_number")}
        rows = [api[r["game_number"]] if str(api.get(r["game_number"], {}).get("status")) in ("3", "3.0") else r for r in rows]
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return rows


if __name__ == "__main__":
    for r in write(sys.argv[1] if len(sys.argv) > 1 else "glg_live"):
        print(r["game_number"], r["home_id"], r["home_goals"], "-", r["away_goals"], r["away_id"], "status", r["status"])

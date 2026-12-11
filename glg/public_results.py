"""Men's GLG scores from the PUBLIC PLL schedule page (no API token needed).

The page embeds the schedule as JSON (slugname, eventStatus, period, clock, homeScore, visitorScore, team officialIds).
Writes the same results.csv that scripts/scrape_glg_live.py writes, so glg.live_sync.apply can merge it.

Final: eventStatus 3, or the PLL has not flipped the flag yet but the game is over: 4th quarter or later, clock 0:00
and the scores differ (sixes overtime keeps going until a period ends with a leader, so a tie at 0:00 is not over).

    python glg/public_results.py glg_live          # write glg_live/results.csv (+ player_box.csv for finals)

Player box scores (primary): the PLL stats site's open GLG API, the same calls the stats.premierlacrosseleague.com
game page makes (no token): /api/glg/intlm/games/<slug>/players/stats is each player's line for THAT game, and
/api/glg/intlm/games/<slug>/playlogs is the play-by-play (saved to playlogs_G<n>.json). Every box is checked against
the final score.

Fallback: the public matchup page (/matchup/intlm/<slug>) embeds homePlayers / awayPlayers, but their stats
are each player's TOURNAMENT TOTALS so far (gamesPlayed counts up), not that game's line. They are written with
basis="totals" and games_played; glg.live_sync.apply turns them into the game's box by subtracting the player's saved
earlier games, and checks the result against the final score. Totals isolate a game only while it is the latest final
for both teams, so a game is fetched only then (games are processed in order on every run).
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
    cm, cs = g.get("clockMinutes"), g.get("clockSeconds")
    return (st == 2 and per >= 4 and cm is not None and cs is not None and int(cm) == 0 and int(cs) == 0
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


MATCHUP = "https://premierlacrosseleague.com/matchup/intlm/{slug}"
GLG_API = "https://stats.premierlacrosseleague.com/api/glg/intlm/games/{slug}"
GLG_HEADERS = {"User-Agent": "Mozilla/5.0", "accept": "*/*", "content-type": "application/json",
               "referer": "https://stats.premierlacrosseleague.com/"}


def fetch_game_box(slug: str, game_number: int, timeout=30) -> list[dict]:
    """The game's own player box from the stats site's GLG API ([] if it has none yet)."""
    r = requests.get(GLG_API.format(slug=slug) + "/players/stats", headers=GLG_HEADERS, timeout=timeout)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    rows = []
    for o in (r.json().get("data") or {}).get("items") or []:
        rows.append({"game_number": game_number, "slug": slug, "team": o.get("teamId"), "official_id": o.get("officialId"),
                     "first_name": o.get("firstName"), "last_name": o.get("lastName"), "position": o.get("position"),
                     "goals": o.get("goals"), "assists": o.get("assists"), "shots": o.get("shots"),
                     "shots_on_goal": o.get("shotsOnGoal"), "ground_balls": o.get("groundBalls"),
                     "turnovers": o.get("turnovers"), "caused_turnovers": o.get("causedTurnovers"),
                     "saves": o.get("saves"), "goals_against": o.get("goalsAgainst"), "touches": o.get("touches"),
                     "two_point_goals": o.get("twoPointGoals"), "games_played": o.get("gamesPlayed"), "basis": "game"})
    return rows


def fetch_playlogs(slug: str, timeout=30) -> list[dict]:
    r = requests.get(GLG_API.format(slug=slug) + "/playlogs", headers=GLG_HEADERS, timeout=timeout)
    if r.status_code == 404:
        return []
    r.raise_for_status()
    return (r.json().get("data") or {}).get("items") or []
BOX_COLS = ["game_number", "slug", "team", "official_id", "first_name", "last_name", "position", "goals", "assists", "shots",
            "shots_on_goal", "ground_balls", "turnovers", "caused_turnovers", "saves", "goals_against", "touches",
            "two_point_goals", "games_played", "basis"]


def _array(t: str, key: str) -> list:
    i = t.find(f'"{key}":[')
    if i < 0:
        return []
    j = t.index("[", i)
    depth, k = 0, j
    for k in range(j, len(t)):
        if t[k] == "[":
            depth += 1
        elif t[k] == "]":
            depth -= 1
            if depth == 0:
                break
    try:
        return json.loads(t[j:k + 1])
    except json.JSONDecodeError:
        return []


def fetch_box(slug: str, game_number: int, timeout=30) -> list[dict]:
    """Player box score of one game from its public matchup page ([] if not available)."""
    r = requests.get(MATCHUP.format(slug=slug), headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
    r.raise_for_status()
    t = r.text.replace('\\"', '"')
    rows = []
    for key in ("homePlayers", "awayPlayers"):
        for o in _array(t, key):
            st = o.get("stats") or {}
            if not isinstance(st, dict) or not st.get("gamesPlayed"):
                continue                                   # dressed but did not play / no stats yet
            team = (o.get("team") or {}).get("officialId") if isinstance(o.get("team"), dict) else o.get("teamId")
            rows.append({"game_number": game_number, "slug": slug, "team": team, "official_id": o.get("officialId"),
                         "games_played": st.get("gamesPlayed"), "basis": "totals",
                         "first_name": o.get("firstName"), "last_name": o.get("lastName"),
                         "position": (o.get("team") or {}).get("position") if isinstance(o.get("team"), dict) else o.get("position"),
                         "goals": st.get("goals"), "assists": st.get("assists"), "shots": st.get("shots"),
                         "shots_on_goal": st.get("shotsOnGoal"), "ground_balls": st.get("groundBalls"),
                         "turnovers": st.get("turnovers"), "caused_turnovers": st.get("causedTurnovers"),
                         "saves": st.get("saves"), "goals_against": st.get("goalsAgainst"), "touches": st.get("touches"),
                         "two_point_goals": st.get("twoPointGoals")})
    return rows


def write(out_dir="glg_live", merge_api=True, box=True) -> list[dict]:
    """Write out_dir/results.csv. If an API scrape already wrote one, API rows win for games it has as final."""
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    try:
        rows = fetch()
    except requests.RequestException as e:
        print(f"public schedule page unavailable: {e!r}")
        rows = []
    p = out / "results.csv"
    if merge_api and p.exists() and p.stat().st_size:
        with open(p, encoding="utf-8") as f:
            api = {int(float(r["game_number"])): r for r in csv.DictReader(f) if r.get("game_number")}
        pub = {r["game_number"]: r for r in rows}
        merged = []
        for g_ in sorted(set(api) | set(pub)):
            a_, b_ = api.get(g_), pub.get(g_)
            if a_ is not None and (b_ is None or str(a_.get("status")) in ("3", "3.0")):
                merged.append({**a_, "game_number": g_})        # API final, or the public page has no row for it
            else:
                merged.append(b_)
        rows = merged
    if not rows:
        print("WARNING: no games found on the public page or in the API scrape")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    if box:
        # box scores for finals; an API box already written for a game is kept (it is the same source data)
        bp = out / "player_box.csv"
        have = []
        if merge_api and bp.exists() and bp.stat().st_size:
            with open(bp, encoding="utf-8") as f:
                have = list(csv.DictReader(f))
        have_g = {int(float(r["game_number"])) for r in have if r.get("game_number") and r.get("goals") not in (None, "")}
        new = []
        fin = [r for r in rows if str(r["status"]) in ("3", "3.0")]
        num = lambda v: None if v in (None, "") else int(float(v))
        for r in fin:
            gno = int(float(r["game_number"]))
            if not r.get("slug"):
                continue
            try:                                            # play-by-play, refreshed every run
                pl = fetch_playlogs(r["slug"])
                if pl:
                    (out / f"playlogs_G{gno}.json").write_text(json.dumps(pl), encoding="utf-8")
            except requests.RequestException as e:
                print(f"play-by-play G{gno}: {e!r}")
            if gno in have_g:
                continue
            try:                                            # the game's own box (stats site GLG API)
                b = fetch_game_box(r["slug"], gno)
            except requests.RequestException as e:
                print(f"box score G{gno} (stats API): {e!r}")
                b = []
            tg = {r["home_id"]: num(r["home_goals"]), r["away_id"]: num(r["away_goals"])}
            sums = {}
            for x in b:
                sums[x["team"]] = sums.get(x["team"], 0) + int(x["goals"] or 0)
            if b and all(sums.get(k) == v for k, v in tg.items() if v is not None):
                new += b
                continue
            if b:
                print(f"box score G{gno} (stats API): player goals {sums} do not match the score {tg}; trying the fallback")
            teams = {r["home_id"], r["away_id"]}
            if any(int(float(x["game_number"])) > gno and teams & {x["home_id"], x["away_id"]} for x in fin):
                print(f"box score G{gno}: a later game is final for these teams, so tournament totals can't isolate "
                      f"it (needs the API box)")
                continue
            try:
                new += fetch_box(r["slug"], gno)
            except requests.RequestException as e:
                print(f"box score G{gno}: {e!r}")
        with open(bp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=BOX_COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows([r for r in have if int(float(r["game_number"])) in have_g] + new)
    return rows


if __name__ == "__main__":
    for r in write(sys.argv[1] if len(sys.argv) > 1 else "glg_live"):
        print(r["game_number"], r["home_id"], r["home_goals"], "-", r["away_goals"], r["away_id"], "status", r["status"])

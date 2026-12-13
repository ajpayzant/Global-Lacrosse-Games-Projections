"""Pre-match projections frozen at kick-off.

Each game's record is (re)written while the game has not started, so it always holds the LAST projection before
kick-off; once the scheduled start time passes it is never changed. Completed games in the Game Center and the
Results & Grading page both use these frozen numbers, so a later override, roster edit or settings change cannot
rewrite what the tool projected before the game.

The projection is the canonical one: default model settings (the sidebar defaults) + the saved overrides + results
and box scores of games that started earlier. The record stores those exact inputs, so the app can rebuild the
identical simulation (same seed) for the full pre-match view, and the headline numbers for grading.

Freezing runs from the app (any page load in the hours before a game) and from the GitHub Action:

    python glg/prematch.py            # freeze every game that starts within the next 8 hours
    python glg/prematch.py --status   # list frozen records

Storage: prematch.json through glg.store (Gist on Streamlit Cloud / Actions, data/glg/ locally).
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from glg import store as S  # noqa: E402

NAME = "prematch.json"
ET = ZoneInfo("America/New_York")
SCHED = ROOT / "data" / "glg" / "glg_mens_schedule.csv"
WINDOW_H = 8          # start refreshing a game's freeze this many hours before kick-off
# the app's sidebar defaults (app/common.py sidebar) - the canonical projection
DEFAULTS = dict(env_goals_prior=16.0, strength_sd=0.10, k_results=4.0, worlds_weight=1.0, k_update=12.0, n_sims=20000,
                env_prior_games=1.0, apg_prior_games=10.0, glg_result_weight=1.5)
# Records frozen before 2026-12-13 stored only the keys above them, and were made with these engine values. Rebuilding
# them with today's defaults would silently change a completed game's pre-match projection, so they are pinned.
LEGACY = dict(env_prior_games=6.0, apg_prior_games=0.0, glg_result_weight=1.5)


def frozen_settings(sk: str) -> str:
    """A frozen record's settings JSON with the pre-2026-12-13 engine values filled in for keys it predates."""
    d = json.loads(sk)
    for k, v in LEGACY.items():
        d.setdefault(k, v)
    return json.dumps(d, sort_keys=True)


def canonical_settings(overrides: dict) -> dict:
    return {**DEFAULTS, "overrides": overrides or {}}


def _sched():
    return pd.read_csv(SCHED).set_index("game_number")


def kickoff_utc(game_number, sched=None) -> datetime | None:
    s = _sched() if sched is None else sched
    if int(game_number) not in s.index:
        return None
    r = s.loc[int(game_number)]
    t = datetime.strptime(f"{r.date} {r.local_time_ET}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
    return t.astimezone(timezone.utc)


def order_key(g, sched=None):
    s = _sched() if sched is None else sched
    return (str(s.loc[int(g), "date"]), str(s.loc[int(g), "local_time_ET"])) if int(g) in s.index else ("9999", "99")


def inputs_before(game_number, results: pd.DataFrame | None, box: pd.DataFrame | None, sched=None):
    """Results / box-score JSON strings of games that started before `game_number` (the app's cache-key format)."""
    s = _sched() if sched is None else sched
    k0 = order_key(game_number, s)
    rk = bk = ""
    if results is not None and len(results):
        r = results[[order_key(g, s) < k0 for g in results.game_number]]
        rk = r.to_json() if len(r) else ""
    if box is not None and len(box):
        b = box[[order_key(g, s) < k0 for g in box.game_number]]
        bk = b.to_json() if len(b) else ""
    return rk, bk


def records() -> dict:
    return S.read_json(NAME, {})


def record(game_number) -> dict | None:
    return records().get(str(int(game_number)))


def started(game_number, now=None) -> bool:
    k = kickoff_utc(game_number)
    return k is not None and (now or datetime.now(timezone.utc)) >= k


def input_hash(sk, rk, bk, home, away):
    return hashlib.sha1("|".join([sk, rk, bk, home, away]).encode()).hexdigest()[:16]


def summarize(sim) -> dict:
    """Headline numbers kept in the record (for grading without re-simulating)."""
    from glg import engine as E
    g = E.game_summary(sim)
    sp, tl = E.main_lines(sim)
    gh, ga = sim["gh"], sim["ga"]
    pl = {}
    for side in ("home", "away"):
        for j, u in enumerate(sim[f"{side}_uids"]):
            G, A = sim[f"{side}_goals"][:, j], sim[f"{side}_assists"][:, j]
            pl[str(u)] = {"g": round(float(G.mean()), 4), "a": round(float(A.mean()), 4),
                          "p_g1": round(float((G >= 1).mean()), 4), "p_g2": round(float((G >= 2).mean()), 4),
                          "p_pts3": round(float((G + A >= 3).mean()), 4)}
    return {"summary": {k: (float(v) if isinstance(v, (int, float, np.floating, np.integer)) else v) for k, v in g.items()},
            "spread": float(sp), "p_cover": float(((gh - ga) + sp > 0).mean()), "total": float(tl),
            "p_over": float(((gh + ga) > tl).mean()), "players": pl}


def build_record(game_number, home, away, sk, rk, bk, sim, source) -> dict:
    return {"game_number": int(game_number), "home": home, "away": away,
            "frozen_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "kickoff_utc": (kickoff_utc(game_number) or datetime.max.replace(tzinfo=timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": source, "key": input_hash(sk, rk, bk, home, away), "sk": sk, "rk": rk, "bk": bk, **summarize(sim)}


def save(recs_new: dict):
    """Merge new records into prematch.json (re-reads first; never touches a game that has started)."""
    if not recs_new:
        return
    cur = records()
    for k, v in recs_new.items():
        if k in cur and started(int(k)) and cur[k].get("source") != "reconstructed":
            continue
        cur[k] = v
    S.write_json(NAME, cur)


def due_games(sched_df: pd.DataFrame, final_games: set, now=None, window_h=WINDOW_H):
    """Scheduled games with both teams known, not final, not started, kicking off within window_h hours."""
    now = now or datetime.now(timezone.utc)
    out = []
    for r in sched_df.itertuples():
        gn = int(r.game_number)
        if r.home == "TBD" or r.away == "TBD" or gn in final_games:
            continue
        k = kickoff_utc(gn)
        if k is not None and now < k <= now + timedelta(hours=window_h):
            out.append((gn, r.home, r.away))
    return out


def run_freeze(window_h=WINDOW_H, source="action"):
    """Stand-alone freeze (GitHub Action): canonical model computed directly with the engine."""
    from glg import engine as E
    sch = _sched().reset_index()
    alias = getattr(E, "ALIAS", {})
    sch["home"] = sch.home_team.map(lambda x: alias.get(x, x))
    sch["away"] = sch.away_team.map(lambda x: alias.get(x, x))
    raw = S.read_csv("glg_results.csv")
    if raw is not None and len(raw):
        ri = raw.set_index("game_number")
        for c in ("home", "away"):
            sch[c] = [ri[c].get(g, x) if x == "TBD" and isinstance(ri[c].get(g, None), str) else x
                      for g, x in zip(sch.game_number, sch[c])]
        res = raw[raw.home_goals.notna() & raw.away_goals.notna() & (raw.home != "TBD")].copy()
    else:
        res = None
    box = S.read_csv("glg_player_games.csv")
    finals = set(res.game_number.astype(int)) if res is not None else set()
    sk = json.dumps(canonical_settings(E.load_overrides()), sort_keys=True)
    cur, new = records(), {}
    for gn, h, a in due_games(sch, finals, window_h=window_h):
        rk, bk = inputs_before(gn, res, box)
        key = input_hash(sk, rk, bk, h, a)
        if cur.get(str(gn), {}).get("key") == key:
            print(f"G{gn} {h} vs {a}: unchanged")
            continue
        st_ = E.Settings(**json.loads(sk))
        P, T, env, _ = E.run(st_, pd.read_json(io.StringIO(rk)) if rk else None, pd.read_json(io.StringIO(bk)) if bk else None)
        sim = E.game_with_players(T, P, env, st_, h, a, gn)
        new[str(gn)] = build_record(gn, h, a, sk, rk, bk, sim, source)
        print(f"G{gn} {h} vs {a}: frozen ({new[str(gn)]['summary']['exp_home']:.1f}-{new[str(gn)]['summary']['exp_away']:.1f})")
    save(new)
    return new


if __name__ == "__main__":
    if "--status" in sys.argv:
        for k, v in sorted(records().items(), key=lambda kv: int(kv[0])):
            print(f"G{k} {v['home']} vs {v['away']} frozen {v['frozen_utc']} ({v['source']}) kick-off {v['kickoff_utc']}")
    else:
        print(f"{len(run_freeze())} game(s) frozen")

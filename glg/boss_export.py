"""BOSS export: GLG player-prop prices in the PLL BOSS Tool's import format (schema v2).

One JSON file per game. For each dressed player and each stat (goals, assists, points):
  * ge_probs: true P(stat >= k) for k = 1..max_k, straight from the game simulation
  * milestones: X+ rungs with fair prob and the margined one-way "yes" price
  * ou: the most balanced .5 line with over/under prices (the BOSS Tool's editor expects it)
Prices use the same margin as the app (engine.PropMargin: each selection at DK's price for
the same bet, plus the extra %), applied to the leaned over prob (engine.lean_over_prob, the
sidebar's over lean), so the file matches what the Game Center shows. fair_prob stays the model's.
Rungs with too little simulated support, or a true prob outside [2%, 98%], are flagged
offerable = false, as in the PLL export.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np

from glg import engine as E

SCHEMA_VERSION = 2
STAT_LABELS = {"goals": "Goals", "assists": "Assists", "points": "Points"}
MILESTONE_MAX = {"goals": 8, "assists": 6, "points": 10}
MIN_SIM_SUPPORT = 50
MIN_PRICE_PROB = 0.02


def _offerable(p, n):
    over, under = int(round(p * n)), n - int(round(p * n))
    if over < MIN_SIM_SUPPORT:
        return False, f"insufficient over support ({over} sims)"
    if under < MIN_SIM_SUPPORT:
        return False, f"insufficient under support ({under} sims)"
    if not MIN_PRICE_PROB <= p <= 1 - MIN_PRICE_PROB:
        return False, f"true probability {p:.1%} outside {MIN_PRICE_PROB:.0%}-{1 - MIN_PRICE_PROB:.0%}"
    return True, ""


def _odds(p, margin):
    return E.fmt_american(float(E.margined([p], margin)[0]))


def _stat_block(x, stat, margin, lean=0.0):
    n, max_k = len(x), MILESTONE_MAX[stat]
    ladder = [float((x >= k).mean()) for k in range(1, max_k + 1)]
    milestones = []
    for k, p in enumerate(ladder, start=1):
        ok, why = _offerable(p, n)
        pc = min(max(p, 1e-4), 1 - 1e-4)
        pl = E.lean_over_prob(x, k - 0.5, lean)
        milestones.append({"threshold": k, "label": f"{k}+", "fair_prob": round(p, 5), "lean_prob": round(pl, 5),
                           "fair_odds": E.fmt_american(pc), "yes_odds": _odds(pl, margin), "no_odds": _odds(1 - pl, margin),
                           "offerable": ok, "suppress_reason": why})
    k_best = int(np.argmin([abs(p - 0.5) for p in ladder]))      # Over k.5 == X >= k+1 == ladder[k]
    p_over = float((x > k_best + 0.5).mean())
    ok, why = _offerable(p_over, n)
    pc = E.lean_over_prob(x, k_best + 0.5, lean)
    return {"proj": round(float(x.mean()), 3), "n_sims": n, "ge_probs": [round(p, 5) for p in ladder],
            "ou": {"line": k_best + 0.5, "fair_over_prob": round(p_over, 5), "over_odds": _odds(pc, margin),
                   "under_odds": _odds(1 - pc, margin), "offerable": ok, "suppress_reason": why},
            "milestones": milestones}


def build_export(sim, P, margin, game_meta=None, lean=0.0):
    """sim = engine.game_with_players output (dressed players only); P = player table; margin = PropMargin."""
    PI = P.set_index("player_uid")
    players = []
    for side in ("home", "away"):
        G, A = sim[f"{side}_goals"], sim[f"{side}_assists"]
        for j, u in enumerate(sim[f"{side}_uids"]):
            stats = {"goals": G[:, j], "assists": A[:, j], "points": G[:, j] + A[:, j]}
            players.append({"player_id": u, "full_name": PI.loc[u, "player"], "team_id": sim[side],
                            "position": PI.loc[u, "pos"],
                            "stats": {k: _stat_block(np.asarray(v, dtype=float), k, margin, lean) for k, v in stats.items()}})
    players.sort(key=lambda r: r["full_name"])
    meta = {"schema_version": SCHEMA_VERSION, "source": "GLG men's sixes projections",
            "generated_at": datetime.now(timezone.utc).isoformat(), "home_team": sim["home"], "away_team": sim["away"],
            "home_team_name": sim["home"], "away_team_name": sim["away"],
            "hold_pct": float(margin), "hold_by_stat": {},
            "margin_method": "one-way: DK two-way curve price for the same bet x (1 + hold_pct), on the leaned prob",
            "prop_lean": float(lean),
            "stat_labels": STAT_LABELS}
    meta.update(game_meta or {})
    return {"meta": meta, "players": players}


def export_json(sim, P, margin, game_meta=None, lean=0.0):
    return json.dumps(build_export(sim, P, margin, game_meta, lean), indent=2)


def suggest_filename(sim, game_meta=None):
    gn = (game_meta or {}).get("game_number")
    tag = f"G{gn}_" if gn else ""
    return f"boss_glg_{tag}{sim['home']}_vs_{sim['away']}.json".replace(" ", "_")

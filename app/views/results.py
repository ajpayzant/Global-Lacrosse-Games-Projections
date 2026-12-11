import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import streamlit as st

import common as C

settings, disp = C.sidebar()
P, T, env, meta = C.model(settings)
sch = C.schedule()
C.page("Results & Grading", "Automatic updates · scores · box scores · grading")

st.subheader("Automatic results updates")
ls_ = C.S.read_json("live_status.json", None)
if ls_ and not ls_.get("games_seen"):
    st.warning(f"The last automatic update ({ls_.get('synced_utc', '?')} UTC) found no games: the PLL page or API may have "
               "changed. Results already saved are kept; enter scores below if needed.")
elif ls_:
    st.success(f"Last update {ls_.get('synced_utc', '?')} UTC · finals applied: {ls_.get('finals_applied') or 'none yet'} · "
               f"player box rows: {ls_.get('box_rows', 0)}"
               + (f" · unmatched players: {', '.join(ls_['unmatched_players'])}" if ls_.get("unmatched_players") else ""))
else:
    st.info("No automatic update has run yet.")
if st.button("🔄 Fetch latest results now", type="primary",
             help="Reads final scores and player box scores from the public PLL pages and applies them (no token "
                  "needed). Run it after each session: the public page shows tournament totals, so each game's "
                  "box is worked out while it is the teams' latest game."):
    import tempfile
    from glg import live_sync, public_results
    try:
        with tempfile.TemporaryDirectory() as td:
            rows = public_results.write(td, merge_api=False)
            res_ = live_sync.apply(td)
        st.cache_data.clear()
        fin = [r for r in rows if str(r["status"]) == "3"]
        st.session_state["fetch_msg"] = (f"Finals applied: " + (", ".join(f"G{r['game_number']} {r['home_id']} {r['home_goals']}-"
                                         f"{r['away_goals']} {r['away_id']}" for r in fin) or "none yet")
                                         + (f" · matchups filled: {res_['matchups_filled']}" if res_.get("matchups_filled") else "")
                                         + (" · " + "; ".join(res_["box_notes"]) if res_.get("box_notes") else ""))
    except Exception as e:
        st.session_state["fetch_msg"] = f"Could not fetch results: {e!r}"
    st.rerun()
if st.session_state.get("fetch_msg"):
    st.info(st.session_state.pop("fetch_msg"))
st.caption("The GitHub Action 'GLG results update' scrapes completed games from the PLL stats API every night after the "
           "day's games (and on demand: repo → Actions → GLG results update → Run workflow) and merges finals and player box "
           "scores here. Manual entries below still work and are kept for games the scrape has not finalised.")

st.subheader("1 · Pre-match freeze")
_pm = C.PM.records()
if _pm:
    st.caption("Frozen automatically at kick-off: " + " · ".join(f"G{k} {v['frozen_utc'][5:16].replace('T', ' ')} UTC"
               + (" (rebuilt)" if v.get("source") == "reconstructed" else "") for k, v in sorted(_pm.items(), key=lambda kv: int(kv[0]))))
else:
    st.caption("Games are frozen automatically in the hours before kick-off.")
with st.expander("Manual snapshot (optional, with your current sidebar settings)"):
    _snap_btn = st.button("📸 Snapshot projections now")
if _snap_btn:
    res = C.results()
    done = set(res.game_number.astype(int)) if len(res) else set()
    snaps = []
    for r in sch.itertuples():
        if r.home == "TBD" or int(r.game_number) in done:
            continue
        s = C.game(settings, r.home, r.away, int(r.game_number))
        g = C.E.game_summary(s)
        sp, tl = C.E.main_lines(s)
        pl = {}
        for side in ("home", "away"):
            for j, u in enumerate(s[f"{side}_uids"]):
                pl[u] = {"g": float(s[f"{side}_goals"][:, j].mean()), "a": float(s[f"{side}_assists"][:, j].mean()),
                         "p_g2": float((s[f"{side}_goals"][:, j] >= 2).mean())}
        snaps.append({"game_number": int(r.game_number), **{k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in g.items()},
                      "spread": sp, "p_cover": float(((s["gh"] - s["ga"]) + sp > 0).mean()), "total": tl,
                      "p_over": float(((s["gh"] + s["ga"]) > tl).mean()), "players": pl})
    key = f"snapshot_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"
    C.S.add_snapshot(key, {"settings": settings, "games": snaps})
    st.success(f"Saved {key} ({len(snaps)} games)")

st.subheader("2 · Enter final scores")
base = sch[["game_number", "date", "home", "away"]].copy()
saved = C.S.read_csv(C.RES_NAME)
if saved is not None and len(saved):
    base = base.drop(columns=["home", "away"]).merge(saved[["game_number", "home", "away", "home_goals", "away_goals"]], on="game_number", how="left")
    sch_i = sch.set_index("game_number")
    base["home"] = base.home.fillna(pd.Series(sch_i.home.reindex(base.game_number).values, index=base.index))
    base["away"] = base.away.fillna(pd.Series(sch_i.away.reindex(base.game_number).values, index=base.index))
else:
    base["home_goals"], base["away_goals"] = np.nan, np.nan
ed = st.data_editor(base[["game_number", "date", "home", "away", "home_goals", "away_goals"]], hide_index=True, width="stretch",
                    disabled=["game_number", "date"],
                    column_config={"home": st.column_config.SelectboxColumn(options=C.NATIONS + ["TBD"]),
                                   "away": st.column_config.SelectboxColumn(options=C.NATIONS + ["TBD"]),
                                   "home_goals": st.column_config.NumberColumn("Home final (incl. OT)", step=1),
                                   "away_goals": st.column_config.NumberColumn("Away final (incl. OT)", step=1)})
st.caption("Set semifinal / final teams here once known (they then appear in the Game Center).")
if st.button("💾 Save scores", type="primary"):
    C.S.write_csv(C.RES_NAME, ed)
    st.cache_data.clear()
    st.success("Saved — environment, team ratings and tournament updated.")
    st.rerun()

st.subheader("3 · Player box scores (optional, updates player shares)")
uid_map = P[["player_uid", "player", "nation"]]
st.download_button("Download player id list", uid_map.to_csv(index=False), "glg_player_ids.csv")
up = st.file_uploader("Upload CSV with columns game_number, player_uid, g, a", type="csv")
if up is not None:
    b = pd.read_csv(up)
    miss = set(b.player_uid) - set(P.player_uid)
    if miss:
        st.error(f"Unknown player_uid(s): {sorted(miss)[:5]}")
    elif st.button(f"💾 Save box score for game(s) {sorted(b.game_number.astype(int).unique().tolist())}", type="primary"):
        old_ = C.pbox()
        if old_ is not None and len(old_):        # replace only the uploaded games; keep every other game's box score
            old_ = old_[~old_.game_number.astype(int).isin(b.game_number.astype(int).unique())]
            b = pd.concat([old_, b], ignore_index=True)
        C.S.write_csv(C.PBOX_NAME, b)
        st.cache_data.clear()
        st.success(f"Saved. Box scores now cover games {sorted(b.game_number.astype(int).unique().tolist())}.")

st.subheader("4 · Grading")
st.caption("Graded against the projection frozen at kick-off (saved automatically before each game). Manual snapshots are "
           "used only for games with no kick-off freeze, and only if taken before the game started with the same home side.")
res = C.results()
pm = C.PM.records()
snaps = C.S.snapshots()
graded = {}                   # game_number -> (source label, game dict in the snapshot format, player dict)
for k_, r_ in pm.items():
    graded[int(k_)] = (("Kick-off freeze" if r_.get("source") != "reconstructed" else "Rebuilt pre-match")
                       + f" {r_['frozen_utc'][:16].replace('T', ' ')}",
                       {"home": r_["home"], "away": r_["away"], **r_["summary"], "spread": r_["spread"], "total": r_["total"]},
                       r_["players"])
for name in sorted(snaps):    # manual snapshots: latest one taken before kick-off, sides checked
    try:
        t_snap = datetime.strptime(name.replace("snapshot_", ""), "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        continue
    for g in snaps[name]["games"]:
        gn = int(g["game_number"])
        if gn in graded and not graded[gn][0].startswith("Snapshot"):
            continue
        ko = C.PM.kickoff_utc(gn)
        if ko is None or t_snap >= ko:
            continue
        graded[gn] = (f"Snapshot {name[9:]}", g, g.get("players", {}))
if not graded or not len(res):
    st.info("Appears once a game has finished.")
else:
    rr = res.set_index("game_number")
    rows = []
    for gn, (fn, g, _pl) in sorted(graded.items()):
        if gn not in rr.index:
            continue
        r = rr.loc[gn]
        hg, ag = (r.home_goals, r.away_goals) if r.home == g["home"] else (r.away_goals, r.home_goals)   # orientation-safe
        if {r.home, r.away} != {g["home"], g["away"]}:
            continue
        hw = float(hg > ag)
        m, t = hg - ag, hg + ag
        rows.append({"Game": gn, "Matchup": f"{g['home']} vs {g['away']}", "Graded vs": fn,
                     "Proj": f"{g['exp_home']:.1f}–{g['exp_away']:.1f}", "Final": f"{int(hg)}–{int(ag)}",
                     "P(home win)": g["p_home"], "Brier": (g["p_home"] - hw) ** 2,
                     "Spread": g["spread"], "Covered": bool(m + g["spread"] > 0), "Total": g["total"], "Over": bool(t > g["total"]),
                     "Margin err": m - g["exp_margin"], "Total err": t - g["exp_total"]})
    if rows:
        d = pd.DataFrame(rows)
        st.dataframe(d.style.format({"P(home win)": "{:.1%}", "Brier": "{:.3f}", "Margin err": "{:+.1f}", "Total err": "{:+.1f}"}), hide_index=True, width="stretch")
        st.write(f"Mean Brier **{d.Brier.mean():.3f}** (coin 0.250) · margin MAE **{d['Margin err'].abs().mean():.1f}** · "
                 f"total bias **{d['Total err'].mean():+.1f}** goals")
        b = C.pbox()
        if b is not None and len(b):
            pr = []
            for x in b.itertuples():
                pl = graded.get(int(x.game_number), (None, None, {}))[2].get(str(x.player_uid))
                if pl is not None:
                    pr.append({"g": x.g, "pg": pl["g"], "a": x.a, "pa": pl["a"]})
            pr = pd.DataFrame(pr)
            if len(pr):
                st.write(f"Players (n={len(pr)}): goals MAE {(pr.g - pr.pg).abs().mean():.2f}, bias {(pr.g - pr.pg).mean():+.2f}; "
                         f"assists MAE {(pr.a - pr.pa).abs().mean():.2f}")

"""Depth Chart: order, usage and OUT overrides per team, a list of every override in effect with its effect,
and each player's career record (PLL field, Championship Series, international sixes, NLL, GLG)."""
from datetime import date

import duckdb
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as C

settings, disp = C.sidebar()
P, T, env, meta = C.model(settings)
P0, *_ = C.model(dict(settings, overrides={}))          # the model with no overrides, to show what each override does
ov = C.E.load_overrides()
WH = C.ROOT / "warehouse" / "sixes.duckdb"

C.page("Depth Chart", "Order the roster, set usage or rule players out, see every override in effect and what it changes, "
                      "and review each player's record in sixes, the PLL and the NLL.")
st.markdown("""<style>
.dc-head {display:flex; align-items:center; gap:16px; flex-wrap:wrap;}
.dc-name {font-size:1.5rem; font-weight:750;}
.dc-status {padding:3px 11px; border-radius:999px; font-size:.78rem; font-weight:700;}
.dc-chips {display:flex; flex-wrap:wrap; gap:6px; margin-top:6px;}
.dc-chip {background: color-mix(in srgb, currentColor 6%, transparent); border:1px solid color-mix(in srgb, currentColor 14%, transparent);
          border-radius:8px; padding:3px 9px; font-size:.82rem;}
.dc-chip.sit {background: rgba(249,115,22,.12); border-color: rgba(249,115,22,.40);}
.dc-chip.out {background: rgba(239,68,68,.12); border-color: rgba(239,68,68,.40); text-decoration:line-through;}
.dc-chip b {opacity:.6; font-weight:650; margin-right:4px;}
.dc-lbl {font-size:.72rem; opacity:.62; text-transform:uppercase; letter-spacing:.06em; font-weight:650; margin-top:12px;}
.dc-pending {background: rgba(59,123,255,.10); border:1px solid rgba(59,123,255,.35); border-radius:10px; padding:10px 14px; font-size:.88rem;}
.dc-bio {opacity:.78; font-size:.92rem; margin:.2rem 0 .6rem;}
</style>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ data
@st.cache_data(show_spinner=False)
def club_usage(mtime):
    con = duckdb.connect(str(WH), read_only=True)
    club = con.execute("""with p as (select 'PLL:'||player_id uid, game_id, team_id, shots, touches, ground_balls gb, caused_turnovers ct
                                     from fact.pll10_player_game where season >= 2024),
                               t as (select game_id, team_id, shots ts, touches tt from fact.pll10_team_game)
                          select uid player_uid, sum(shots)/sum(ts) shot_share, sum(touches)/nullif(sum(tt),0) club_touch_share,
                                 (sum(gb)+sum(ct))/count(*) def_events_pg
                          from p join t using (game_id, team_id) group by 1""").df()
    nat = con.execute("""select p.player_uid, count(*) nat_gp, sum(p.goals) nat_g, sum(t.goals) nat_tg
                         from fact.sixes_player_game p join fact.sixes_team_game t using (game_key, team)
                         where p.source='intl' group by 1""").df()
    con.close()
    return club.merge(nat, on="player_uid", how="outer")


@st.cache_data(show_spinner=False)
def rate_stats(mtime):
    """Per-player rates for the depth chart views: PLL field (2024-26 and career), NLL regular season (2023-24 on),
    Championship Series and international sixes (per game and share of team goals)."""
    con = duckdb.connect(str(WH), read_only=True)
    pll = con.execute("""select 'PLL:'||player_id player_uid,
                                count(*) filter (where season >= 2024) pll_gp24,
                                sum(goals) filter (where season >= 2024) * 1.0 / nullif(count(*) filter (where season >= 2024), 0) pll_g24,
                                sum(assists) filter (where season >= 2024) * 1.0 / nullif(count(*) filter (where season >= 2024), 0) pll_a24,
                                sum(shots) filter (where season >= 2024) * 1.0 / nullif(count(*) filter (where season >= 2024), 0) pll_sh24,
                                sum(goals) filter (where season >= 2024) * 1.0 / nullif(sum(shots) filter (where season >= 2024), 0) pll_shpct24,
                                count(*) pll_gp, sum(points) * 1.0 / count(*) pll_ppg
                         from fact.pll10_player_game group by 1""").df()
    nll = con.execute("""select player_uid, sum(games_played) nll_gp23, sum(goals) * 1.0 / nullif(sum(games_played), 0) nll_g23,
                                sum(assists) * 1.0 / nullif(sum(games_played), 0) nll_a23, sum(points) * 1.0 / nullif(sum(games_played), 0) nll_ppg23
                         from fact.nll_player_season where is_playoffs = 0 and season >= '2023-24' group by 1""").df()
    six = con.execute("""select p.player_uid, p.source, count(*) gp, sum(p.goals) * 1.0 / count(*) g, sum(p.assists) * 1.0 / count(*) a,
                                sum(p.shots) * 1.0 / count(*) sh, sum(p.goals) * 1.0 / nullif(sum(t.goals), 0) gshare,
                                sum(p.touches) * 1.0 / nullif(count(*) filter (where p.touches is not null), 0) tch
                         from fact.sixes_player_game p join fact.sixes_team_game t using (game_key, team) group by 1, 2""").df()
    con.close()
    six = six.pivot(index="player_uid", columns="source")
    six.columns = [f"{src}_{c}" for c, src in six.columns]
    return pll.merge(nll, on="player_uid", how="outer").merge(six.reset_index(), on="player_uid", how="outer")


@st.cache_data(show_spinner=False)
def careers(uids, mtime):
    """Career tables for the given players: PLL field by season, sixes games (CS + international), NLL seasons, bio."""
    con = duckdb.connect(str(WH), read_only=True)
    con.register("u", pd.DataFrame({"player_uid": list(uids)}))
    pll = con.execute("""select 'PLL:'||player_id player_uid, season, competition_type, team_id team, count(*) gp,
                                sum(goals) g, sum(two_point_goals) g2, sum(assists) a, sum(points) pts, sum(shots) sh,
                                sum(ground_balls) gb, sum(caused_turnovers) ct, sum(saves) sv, sum(goals_against) ga
                         from fact.pll10_player_game where 'PLL:'||player_id in (select player_uid from u)
                         group by all order by season""").df()
    six = con.execute("""select p.player_uid, p.date, p.competition, g.event, p.team, p.opp, p.goals g, p.two_pt_goals g2,
                                p.assists a, p.shots sh, p.ground_balls gb, p.caused_turnovers ct, p.saves sv, p.goals_against ga,
                                t.goals team_g, t.goals_against team_ga
                         from fact.sixes_player_game p join fact.sixes_game g using (game_key)
                         join fact.sixes_team_game t on t.game_key = p.game_key and t.team = p.team
                         where p.player_uid in (select player_uid from u) order by p.date""").df()
    nll = con.execute("""select player_uid, season, stage, team, games_played gp, goals g, assists a, points pts,
                                loose_balls lb, caused_turnovers ct, goalie_saves sv, goalie_sv_pct sv_pct
                         from fact.nll_player_season where player_uid in (select player_uid from u)
                         order by season""").df()
    bio = con.execute("""select r.player_uid, r.pro_teams, r.college glg_college, r.jersey, d.position bio_pos, d.dob, d.college,
                                d.hometown from src.glg_roster r left join core.dim_player d using (player_uid)
                         where r.player_uid in (select player_uid from u)""").df()
    con.close()
    return pll, six, nll, bio


mtime = WH.stat().st_mtime
D = P.merge(club_usage(mtime), on="player_uid", how="left")
D["nat_share"] = D.nat_g / D.nat_tg
D = D.merge(rate_stats(mtime), on="player_uid", how="left")
_box = C.S.read_csv(C.PBOX_NAME) if hasattr(C, "S") else None
if _box is not None and len(_box):
    _bx = _box.groupby("player_uid").agg(glg_sh=("shots", "sum"), glg_tch=("touches", "sum"), glg_n=("game_number", "nunique"))
    D = D.merge(_bx, on="player_uid", how="left")
    for c_ in ("glg_sh", "glg_tch"):
        D[c_ + "_pg"] = D[c_] / D.glg_n
else:
    D["glg_sh_pg"] = D["glg_tch_pg"] = np.nan


def _game_share(df, col):
    """Share of the team's goals / assists in a game: players who sit (or are OUT) get 0 and the dressed field
    players' shares are re-scaled to 100%, exactly as engine.allocate does in the simulation."""
    on = (df.pos != "G") & df.active & df.dressed_default
    tot = df[col].where(on, 0.0).groupby(df.nation).transform("sum")
    return (df[col].where(on, 0.0) / tot.where(tot > 0, 1)).where(df.pos != "G")


P0 = P0.assign(game_g=_game_share(P0, "share_g"), game_a=_game_share(P0, "share_a"))
D["game_g"], D["game_a"] = _game_share(D, "share_g"), _game_share(D, "share_a")
D["game_u"] = _game_share(D, "usage_hat")          # touch share of the game: sits = 0, dressed re-scaled to 100%
D = D.merge(P0[["player_uid", "game_g", "game_a", "depth_rank"]].rename(
    columns={"game_g": "base_g", "game_a": "base_a", "depth_rank": "base_rank"}), on="player_uid", how="left")


# ------------------------------------------------------------------ team header
team = st.pills("Team", C.NATIONS, default="USA", key="dc_team", label_visibility="collapsed") or "USA"
d = D[D.nation == team].copy()
po = ov.get("player", {})
active_f = d[(d.pos != "G") & d.active].sort_values("depth_rank")
out_f = d[(d.pos != "G") & ~d.active]
goalies = d[d.pos == "G"]
sch = C.schedule()
team_games = [int(r.game_number) for r in sch.itertuples() if team in (r.home, r.away)]


def team_overrides():
    """Every saved override touching this team: (key, type, player, setting) - key is what Remove pops."""
    rows, nm = [], dict(zip(d.player_uid, d.player))
    if team in ov.get("depth", {}):
        moved = active_f[active_f.depth_rank != active_f.base_rank]
        rows.append((("depth", team), "Depth chart order", f"{len(moved)} player(s) moved",
                     ", ".join(f"{r.player} {int(r.base_rank)}→{int(r.depth_rank)}" for r in moved.itertuples()
                               if pd.notna(r.base_rank)) or "same as model order"))
    for u, v in ov.get("usage", {}).items():
        if u in nm and v not in (None, ""):
            base = d.loc[d.player_uid == u, "usage_hat"].iloc[0]
            rows.append((("usage", u), "Usage share", nm[u], f"{float(v):.1%} (model {base:.1%} of dressed usage)" if pd.notna(base) else f"{float(v):.1%}"))
    for u, o in po.items():
        if u not in nm:
            continue
        for k_, lbl in (("out", "Ruled out"), ("g_mult", "Goal rating ×"), ("a_mult", "Assist rating ×"),
                        ("g_rate", "Goal rating set"), ("a_rate", "Assist rating set")):
            if o.get(k_) not in (None, "", False):
                rows.append((("player", u, k_), lbl, nm[u], "OUT for every game" if k_ == "out" else f"{float(o[k_]):.2f}"))
    for gn, lo in ov.get("lineups", {}).items():
        if team in lo:
            rows.append((("lineups", gn, team), f"Game {gn} lineup", ", ".join(nm.get(u, u) for u in lo[team]) or "nobody",
                         "not dressed in that game"))
    t_ = ov.get("team", {}).get(team)
    if t_:
        rows.append((("team", team), "Team rating", team, f"attack {t_.get('att', 0):+.3f}, defence {t_.get('def', 0):+.3f}"))
    for gn, g_ in ov.get("game", {}).items():
        if int(gn) in team_games and g_:
            rows.append((("game", gn), f"Game {gn} expected goals", team,
                         ", ".join(f"{k_.replace('_mu', '')} {v:.1f}" for k_, v in g_.items())))
    if ov.get("env_goals"):
        rows.append((("env_goals",), "Scoring environment (all teams)", "All", f"{float(ov['env_goals']):.2f} goals / team"))
    return rows


TOV = team_overrides()
edited = team in ov.get("depth", {}) or any(k[0] in ("usage", "player") for k, *_ in TOV)
status = ("Edited", "#D97706", "rgba(245,158,11,.16)") if edited else ("Model default", "#16A34A", "rgba(22,163,74,.14)")


def chips(df, cls=""):
    return "".join(f"<span class='dc-chip {cls}'><b>{int(r.depth_rank) if pd.notna(r.depth_rank) else '–'}</b>{r.player}</span>"
                   for r in df.itertuples())


st.markdown(f"""<div class='card'>
  <div class='dc-head'>{C.badge(team)}<span class='dc-name'>{team}</span>
    <span class='dc-status' style='color:{status[1]};background:{status[2]}'>{status[0]}</span>
    <span class='note'>{len(TOV)} override(s) in effect · {len(active_f)} field players available, {int(active_f.dressed_default.sum())} dress by default
    · {len(goalies)} goalies</span></div>
  <div class='dc-lbl'>Dressed (default)</div><div class='dc-chips'>{chips(active_f[active_f.dressed_default])}</div>
  <div class='dc-lbl'>Sits (12-player game roster)</div><div class='dc-chips'>{chips(active_f[~active_f.dressed_default], 'sit') or "<span class='note'>nobody</span>"}</div>
  {"<div class='dc-lbl'>Ruled out</div><div class='dc-chips'>" + chips(out_f, 'out') + "</div>" if len(out_f) else ""}
  <div class='dc-lbl'>Goalies</div><div class='dc-chips'>{"".join(f"<span class='dc-chip'>{g}</span>" for g in goalies.player)}</div>
</div>""", unsafe_allow_html=True)
st.write("")


def save(new_ov, msg):
    C.E.save_overrides(new_ov)
    st.cache_data.clear()
    st.session_state["dc_toast"] = msg
    st.rerun()


if st.session_state.get("dc_toast"):
    st.toast(st.session_state.pop("dc_toast"))

_box = C.pbox()
_glg_n = int(d.glg_games.fillna(0).max()) if "glg_games" in d else 0
if team in ov.get("depth", {}) and _glg_n > 0:
    _diff = [r.player for r in active_f.itertuples() if r.dressed_default != P0.set_index("player_uid").dressed_default.get(r.player_uid, r.dressed_default)]
    st.warning(f"**{team}'s saved depth chart overrides what the GLG games show.** {team} has played {_glg_n} GLG game(s); the "
               "data-driven order uses who actually played and their share of touches. "
               + (f"Players dressed differently from the data: {', '.join(_diff)}. " if _diff else "")
               + "Use the button to switch to the data-driven order (your usage / OUT overrides stay).")
    if st.button(f"Use the data-driven order for {team}", key=f"dd_{team}"):
        new = dict(ov); new["depth"] = {k_: v for k_, v in ov.get("depth", {}).items() if k_ != team}
        save(new, f"{team} now follows the data-driven order")
if (d.get("glg_sat_last") == True).any():
    st.caption("🪑 Sat their team's last GLG game: " + ", ".join(d[d.glg_sat_last == True].player)
               + ". They are ranked below everyone who played (in past sixes events a player who sat played the next game "
                 "54% of the time, vs 96% for players who played).")

tab_dc, tab_ov, tab_car, tab_how = st.tabs(["📋 Depth chart", f"🎛️ Overrides in effect ({len(TOV)})", "📈 Player careers", "ℹ️ How it works"])

# ------------------------------------------------------------------ depth chart editor
with tab_dc:
    field = pd.concat([active_f, out_f.assign(depth_rank=np.nan)], ignore_index=True)
    n_act = len(active_f)
    gp_ = field.glg_games.fillna(0) if "glg_games" in field else pd.Series(0, index=field.index)
    per = lambda c: (field[c] / gp_.where(gp_ > 0)) if c in field else np.nan
    tbl = pd.DataFrame({
        "player_uid": field.player_uid,
        "Spot": field.depth_rank,
        "Player": field.player, "Pos": field.pos,
        "Status": np.where(~field.active, "OUT", np.where(field.dressed_default, "Dresses", "Sits"))
                  + np.where(field.get("glg_sat_last", pd.Series(False, index=field.index)).fillna(False).astype(bool), " 🪑", ""),
        "OUT": ~field.active,
        "Usage override": pd.to_numeric(pd.Series([ov.get("usage", {}).get(u) for u in field.player_uid]), errors="coerce").astype(float),
        "Model usage": field.usage_hat,
        "GLG usage": field.glg_touch_sh if "glg_touch_sh" in field else np.nan,
        # model projection
        "Touch %": field.game_u.fillna(0.0),
        "Goal %": field.game_g.fillna(0.0),
        "Assist %": field.game_a.fillna(0.0),
        "Δ goal %": (field.game_g.fillna(0.0) - field.base_g.fillna(0.0)) * 100,
        "Model spot": field.base_rank,
        "G rating": field.talent_g, "A rating": field.talent_a,
        "Based on": field.prior_kind,
        # GLG
        "GP": gp_,
        "G": field.get("glg_g"), "A": field.get("glg_a"),
        "G/gm": per("glg_g"), "A/gm": per("glg_a"), "P/gm": (per("glg_g") + per("glg_a")),
        "Shots/gm": field.get("glg_sh_pg"), "Touches/gm": field.get("glg_tch_pg"),
        "Touch % (GLG)": field.get("glg_touch_sh"),
        # pro
        "PLL GP": field.pll_gp24, "PLL G/gm": field.pll_g24, "PLL A/gm": field.pll_a24, "PLL shots/gm": field.pll_sh24,
        "PLL sh%": field.pll_shpct24, "PLL touch %": field.club_touch_share, "PLL shot %": field.shot_share,
        "Career GP": field.pll_gp, "Career P/gm": field.pll_ppg,
        "NLL GP": field.nll_gp23, "NLL G/gm": field.nll_g23, "NLL A/gm": field.nll_a23, "NLL P/gm": field.nll_ppg23,
        # sixes history
        "CS GP": field.get("pll_cs_gp"), "CS G/gm": field.get("pll_cs_g"), "CS A/gm": field.get("pll_cs_a"),
        "CS goal %": field.get("pll_cs_gshare"), "CS touches/gm": field.get("pll_cs_tch"),
        "Intl GP": field.get("intl_gp"), "Intl G/gm": field.get("intl_g"), "Intl A/gm": field.get("intl_a"),
        "Intl shots/gm": field.get("intl_sh"), "Intl goal %": field.get("intl_gshare"),
    })
    VIEWS = {
        "Model": ["Touch %", "Goal %", "Assist %", "Δ goal %", "Model spot", "G rating",
                  "A rating", "Based on"],
        "GLG": ["GP", "G", "A", "G/gm", "A/gm", "P/gm", "Shots/gm", "Touches/gm",
                       "Goal %"],
        "Pro": ["PLL GP", "PLL G/gm", "PLL A/gm", "PLL shots/gm", "PLL sh%", "PLL touch %",
                            "PLL shot %", "Career GP", "Career P/gm", "NLL GP", "NLL G/gm", "NLL A/gm", "NLL P/gm"],
        "Sixes": ["CS GP", "CS G/gm", "CS A/gm", "CS goal %", "CS touches/gm", "Intl GP", "Intl G/gm", "Intl A/gm",
                          "Intl shots/gm", "Intl goal %", "Goal %"],
    }
    VIEW_HELP = {
        "Model": "What the model uses for the next game: touch (usage) share, share of the team's goals and assists "
                            "(players who sit 0%), the change your overrides make, and his per-game goal / assist ratings.",
        "GLG": "This tournament: totals and per-game averages from the official box scores, and his share of his team's "
                      "touches (the strongest single-game usage signal).",
        "Pro": "PLL field 2024-26 per game (plus career), PLL touch / shot share of his club, NLL regular season "
                           "2023-24 on.",
        "Sixes": "Championship Series (PLL sixes) and past international sixes: per game and share of team goals.",
    }
    left = st.container()
    with left:
        view = st.segmented_control("Show", list(VIEWS), default="Model", key=f"dc_view_{team}",
                                    help="Switch the stats beside the editable columns; edits are kept when you switch.") \
            or "Model"
        st.caption(VIEW_HELP[view] + " Edit **Spot** to move a player, tick **OUT** to rule him out of every game, or type a "
                   "**Usage** override (share of team usage, e.g. 7%), then Save. Spot 11 sits by default (12-player game "
                   "rosters include two goalies).")
        key = f"dc_{team}_{abs(hash((tuple(tbl.player_uid), tuple(tbl.Spot.fillna(0)), str(ov.get('usage', {})), str(po)))) % 10**9}"
        ed = st.data_editor(
            tbl, hide_index=True, width="stretch", height=min(42 + 35 * len(tbl), 520), key=key,
            disabled=[c for c in tbl.columns if c not in ("Spot", "OUT", "Usage override")],
            column_order=["Spot", "Player", "Pos", "Status", "OUT", "GLG usage", "Model usage", "Usage override"]
                         + [c for c in VIEWS[view] if c not in ("Model usage", "GLG usage")],
            column_config={
                "player_uid": None,
                "Spot": st.column_config.NumberColumn("Spot ✏️", min_value=1, max_value=max(n_act, 1), step=1, format="%d", width="small",
                                                      help="Type the new spot: the player moves there and everyone in between shifts by one"),
                "Player": st.column_config.TextColumn(width="medium"),
                "Pos": st.column_config.TextColumn(width="small", help="Position from his pro/sixes record (sixes has no fixed positions)"),
                "Status": st.column_config.TextColumn(width="small", help="Dresses / Sits by default (depth chart) or OUT"),
                "OUT": st.column_config.CheckboxColumn("OUT ✏️", width="small", help="Rule out for every game; his share goes to teammates"),
                "Model usage": st.column_config.NumberColumn(
                    "Model usage", format="percent",
                    help="The model's expected share of team touches for this player, blending his GLG usage with his "
                         "pre-tournament profile. This is the number a Usage override replaces. Spread over the whole roster, "
                         "so a player who sits still shows one."),
                "GLG usage": st.column_config.NumberColumn(
                    "GLG usage", format="percent",
                    help="Actual: his share of his team's touches in the GLG games he played (official box scores)"),
                "Usage override": st.column_config.NumberColumn("Usage ✏️", format="percent", min_value=0.0, max_value=0.35, step=0.005,
                                                                help="Optional: his share of team usage (same scale as Model usage), e.g. 0.07 = 7%. Blank = model."),
                "Goal %": st.column_config.ProgressColumn("Proj. goal %", format="percent", min_value=0.0, max_value=0.2,
                                                              help="Share of his team's goals in the next game (sits = 0%), after overrides"),
                "Δ goal %": st.column_config.NumberColumn("Δ goal %", format="%+.1f pp",
                                                          help="Goal share minus the model with no overrides (percentage points)"),
                "Touch %": st.column_config.ProgressColumn("Proj. touch %", format="percent", min_value=0.0, max_value=0.2,
                                                               help="Share of his team's touches in the next game (sits = 0%; dressed players add to 100%)"),
                "Based on": st.column_config.TextColumn(help="Which records the rating is built from"),
                "Assist %": st.column_config.NumberColumn("Proj. assist %", format="percent", help="Share of his team's assists in the next game (sits = 0%)"),
                "Model spot": st.column_config.NumberColumn(format="%d", help="Spot in the model's own order (no overrides)"),
                "G rating": st.column_config.NumberColumn(format="%.2f", help="Model goals per game vs an average sixes opponent, before team context"),
                "A rating": st.column_config.NumberColumn(format="%.2f", help="Model assists per game vs an average sixes opponent"),
                "GP": st.column_config.NumberColumn(format="%d"),
                "G": st.column_config.NumberColumn(format="%d"),
                "A": st.column_config.NumberColumn(format="%d"),
                "G/gm": st.column_config.NumberColumn(format="%.2f"),
                "A/gm": st.column_config.NumberColumn(format="%.2f"),
                "P/gm": st.column_config.NumberColumn(format="%.2f"),
                "Shots/gm": st.column_config.NumberColumn(format="%.2f"),
                "Touches/gm": st.column_config.NumberColumn(format="%.2f"),
                "Touch % (GLG)": st.column_config.NumberColumn("GLG touch %", format="percent", help="Share of his team's touches in the GLG games he played (actual)"),
                "PLL GP": st.column_config.NumberColumn(format="%d"),
                "PLL G/gm": st.column_config.NumberColumn(format="%.2f"),
                "PLL A/gm": st.column_config.NumberColumn(format="%.2f"),
                "PLL shots/gm": st.column_config.NumberColumn(format="%.2f"),
                "PLL sh%": st.column_config.NumberColumn(format="percent", help="PLL shooting % (goals / shots) 2024-26"),
                "PLL touch %": st.column_config.NumberColumn(format="percent", help="Share of his PLL club's touches 2024-26"),
                "PLL shot %": st.column_config.NumberColumn(format="percent", help="Share of his PLL club's shots 2024-26"),
                "Career GP": st.column_config.NumberColumn(format="%d"),
                "Career P/gm": st.column_config.NumberColumn(format="%.2f"),
                "NLL GP": st.column_config.NumberColumn(format="%d", help="Regular season 2023-24 on"),
                "NLL G/gm": st.column_config.NumberColumn(format="%.2f"),
                "NLL A/gm": st.column_config.NumberColumn(format="%.2f"),
                "NLL P/gm": st.column_config.NumberColumn(format="%.2f"),
                "CS GP": st.column_config.NumberColumn(format="%d", help="PLL Championship Series (sixes) games"),
                "CS G/gm": st.column_config.NumberColumn(format="%.2f"),
                "CS A/gm": st.column_config.NumberColumn(format="%.2f"),
                "CS goal %": st.column_config.NumberColumn(format="percent"),
                "CS touches/gm": st.column_config.NumberColumn(format="%.2f"),
                "Intl GP": st.column_config.NumberColumn(format="%d", help="Past international sixes games"),
                "Intl G/gm": st.column_config.NumberColumn(format="%.2f"),
                "Intl A/gm": st.column_config.NumberColumn(format="%.2f"),
                "Intl shots/gm": st.column_config.NumberColumn(format="%.2f"),
                "Intl goal %": st.column_config.NumberColumn(format="percent"),})

        # ---- what would change
        old_spot = dict(zip(tbl.player_uid, tbl.Spot))
        new_spot = dict(zip(ed.player_uid, ed.Spot))
        nm = dict(zip(tbl.player_uid, tbl.Player))
        changes = []
        act_old = [u for u in tbl.player_uid if not tbl.set_index("player_uid").OUT[u]]
        new_out = {u for u, o in zip(ed.player_uid, ed.OUT) if o}
        for u in tbl.player_uid:
            was_out = bool(tbl.set_index("player_uid").OUT[u])
            if (u in new_out) != was_out:
                changes.append(f"{nm[u]} {'ruled OUT' if u in new_out else 'back IN'}")
        moves = {u: new_spot[u] for u in act_old if u not in new_out and pd.notna(new_spot.get(u)) and pd.notna(old_spot[u])
                 and int(new_spot[u]) != int(old_spot[u])}
        changes += [f"{nm[u]} → spot {int(s)}" for u, s in moves.items()]
        old_u = ov.get("usage", {})
        new_usage = {u: (float(v) if pd.notna(v) else None) for u, v in zip(ed.player_uid, ed["Usage override"])}
        for u, nv in new_usage.items():
            ovv = old_u.get(u)
            if (nv is None) != (ovv is None) or (nv is not None and abs(nv - float(ovv)) > 1e-9):
                changes.append(f"{nm[u]} usage {'cleared' if nv is None else format(nv, '.1%')}")
        if changes:
            st.markdown("<div class='dc-pending'><b>Unsaved changes:</b> " + " · ".join(changes) + "</div>", unsafe_allow_html=True)
        b1, b2, b3, _ = st.columns([1.1, 0.9, 1.2, 1.3])
        if b1.button("💾 Save changes", type="primary", disabled=not changes, width="stretch"):
            new = dict(ov)
            keep_act = [u for u in act_old if u not in new_out]
            order = C.reorder_by_moves(keep_act, {u: old_spot[u] for u in keep_act},
                                       {u: (moves.get(u, old_spot[u])) for u in keep_act})
            order += [u for u in tbl.player_uid if u not in act_old and u not in new_out]   # players brought back go last
            default = [u for u in P0[(P0.nation == team) & (P0.pos != "G")].sort_values("depth_rank").player_uid if u in order]
            new["depth"] = dict(ov.get("depth", {}))
            if order == default or not (moves or team in new["depth"]):
                new["depth"].pop(team, None)
            else:
                new["depth"][team] = order
            new["usage"] = dict(ov.get("usage", {}))
            for u, nv in new_usage.items():
                new["usage"].pop(u, None)
                if nv is not None:
                    new["usage"][u] = nv
            new["player"] = {u: dict(o) for u, o in po.items()}
            for u in tbl.player_uid:
                o = new["player"].setdefault(u, {})
                o.pop("out", None)
                if u in new_out:
                    o["out"] = True
                if not o:
                    new["player"].pop(u)
            save(new, f"{team} depth chart saved")
        if b2.button("Discard", disabled=not changes, width="stretch"):
            st.session_state.pop(key, None)
            st.rerun()
        if b3.button("Reset team to model", disabled=not edited, width="stretch",
                     help="Clears this team's depth order, usage overrides and OUT flags (rating overrides stay)"):
            new = dict(ov)
            new["depth"] = {k_: v for k_, v in ov.get("depth", {}).items() if k_ != team}
            new["usage"] = {u: v for u, v in ov.get("usage", {}).items() if u not in set(d.player_uid)}
            new["player"] = {u: {k_: v for k_, v in o.items() if not (k_ == "out" and u in set(d.player_uid))} for u, o in po.items()}
            new["player"] = {u: o for u, o in new["player"].items() if o}
            save(new, f"{team} reset to the model")

    st.write("")
    right, right2 = st.columns([1.2, 1], gap="large")
    with right:
        f = field[field.active].sort_values("depth_rank", ascending=False)
        col = [C.COLOR[team] if x else C.muted() for x in f.dressed_default]
        lbl = [f"{int(r.depth_rank)}. {r.player}" for r in f.itertuples()]
        fig = go.Figure()
        fig.add_bar(y=lbl, x=f.game_g, orientation="h", marker_color=col, name="Goal share",
                    text=[f"{x:.1%}" if x > 0 else "sits" for x in f.game_g], textposition="inside", insidetextanchor="end", textfont=dict(color="white"),
                    hovertemplate="%{y}<br>goal share %{x:.1%}<extra></extra>")
        fig.add_scatter(y=lbl, x=f.base_g, mode="markers", name="Model (no overrides)",
                        marker=dict(symbol="line-ns-open", size=18, color="#F59E0B", line=dict(width=3, color="#F59E0B")),
                        hovertemplate="model %{x:.1%}<extra></extra>")
        C.fig_layout(fig, 90 + 34 * len(f), "Projected goal share by spot", legend_below=True, xaxis_tickformat=".0%",
                     showlegend=True)
        fig.update_xaxes(range=[0, max(f.game_g.max(), f.base_g.max()) * 1.12])
        st.plotly_chart(fig, width="stretch")
        st.caption("Share of the team's goals in a game. Coloured = dresses · grey = sits (no projection: his share goes to the "
                   "players who dress) · orange tick = the model with no overrides.")
    with right2:
        u_ = field[field.active].sort_values("depth_rank")
        fig2 = go.Figure()
        fig2.add_bar(x=u_.depth_rank.astype(int), y=u_.game_u.fillna(0), name="Projected touch share",
                     marker_color=[C.COLOR[team] if x else C.muted() for x in u_.dressed_default], opacity=.85,
                     customdata=u_.player, hovertemplate="%{customdata}<br>touch share %{y:.1%}<extra></extra>")
        fig2.add_scatter(x=u_.depth_rank.astype(int), y=u_.club_touch_share, mode="markers", name="Club touch share",
                         marker=dict(size=10, color=C.ink()), customdata=u_.player,
                         hovertemplate="%{customdata}<br>club touch %{y:.1%}<extra></extra>")
        C.fig_layout(fig2, 90 + 34 * len(f), "Projected touch share vs PLL club touch share, by spot", legend_below=True,
                     yaxis_tickformat=".0%", xaxis_dtick=1, xaxis_title="Spot", showlegend=True)
        st.plotly_chart(fig2, width="stretch")
        st.caption("Projected touch share = his share of the team's touches in the next game (players who sit get 0; the "
                   "dressed players add up to 100%). Dots = PLL club touch share (blank for non-pros).")

# ------------------------------------------------------------------ overrides in effect
with tab_ov:
    if not TOV:
        st.success(f"No overrides touch {team}: everything shown is the model's own projection.")
    else:
        st.caption("Every saved override that affects this team. Tick **Remove** and click the button to clear it. Rating, team and "
                   "game overrides are edited on *Ratings & Overrides*; game-day lineups on *Game Center → Lineups*.")
        otbl = pd.DataFrame([{"Remove": False, "Type": t_, "Player / team": who, "Setting": what} for _, t_, who, what in TOV])
        oed = st.data_editor(otbl, hide_index=True, width="stretch", disabled=["Type", "Player / team", "Setting"],
                             key=f"ovt_{team}_{abs(hash(str(TOV))) % 10**9}",
                             column_config={"Remove": st.column_config.CheckboxColumn(width="small"),
                                            "Setting": st.column_config.TextColumn(width="large")})
        pick = [TOV[i][0] for i in oed.index[oed.Remove]]
        if st.button(f"🗑️ Remove {len(pick)} selected", disabled=not pick, type="primary"):
            new = {k_: (dict(v) if isinstance(v, dict) else v) for k_, v in ov.items()}
            for k_ in pick:
                if k_[0] == "env_goals":
                    new.pop("env_goals", None)
                elif k_[0] == "player":
                    o = dict(new["player"].get(k_[1], {})); o.pop(k_[2], None)
                    new["player"] = {**new["player"], k_[1]: o} if o else {u: v for u, v in new["player"].items() if u != k_[1]}
                elif k_[0] == "lineups":
                    g_ = {n_: v for n_, v in new["lineups"].get(k_[1], {}).items() if n_ != k_[2]}
                    new["lineups"] = {**new["lineups"], k_[1]: g_} if g_ else {gk: v for gk, v in new["lineups"].items() if gk != k_[1]}
                else:
                    new[k_[0]] = {kk: v for kk, v in new.get(k_[0], {}).items() if kk != k_[1]}
            save(new, f"Removed {len(pick)} override(s)")

    st.markdown("##### What the overrides change")
    eff = d[d.pos != "G"].assign(dg=lambda x: (x.game_g.fillna(0) - x.base_g.fillna(0)) * 100,
                                 da=lambda x: (x.game_a.fillna(0) - x.base_a.fillna(0)) * 100)
    eff = eff[(eff.dg.abs() > 0.05) | (eff.da.abs() > 0.05) | ~eff.active]
    if eff.empty:
        st.caption("No player's projected share differs from the model.")
    else:
        e = eff.sort_values("dg")
        fig = go.Figure(go.Bar(y=e.player, x=e.dg, orientation="h",
                               marker_color=["#DC2626" if v < 0 else "#16A34A" for v in e.dg],
                               text=[f"{v:+.1f} pp" for v in e.dg], textposition="outside", cliponaxis=False))
        C.fig_layout(fig, 80 + 30 * len(e), "Goal share vs the model with no overrides (percentage points)",
                     xaxis_ticksuffix=" pp")
        st.plotly_chart(fig, width="stretch")
        st.dataframe(pd.DataFrame({"Player": e.player, "Model goal share": e.base_g, "Now": e.game_g.fillna(0), "Δ goals (pp)": e.dg,
                                   "Model assist share": e.base_a, "Now ": e.game_a.fillna(0), "Δ assists (pp)": e.da}),
                     hide_index=True, width="stretch",
                     column_config={c_: st.column_config.NumberColumn(format="percent") for c_ in
                                    ("Model goal share", "Now", "Model assist share", "Now ")} |
                                   {c_: st.column_config.NumberColumn(format="%+.1f") for c_ in ("Δ goals (pp)", "Δ assists (pp)")})
    n_other = sum(1 for n_ in C.NATIONS if n_ != team and n_ in ov.get("depth", {})) + \
        sum(1 for u in list(ov.get("usage", {})) + list(po) if u not in set(d.player_uid))
    if n_other:
        st.caption(f"Other teams have {n_other} override(s) as well; pick the team above to see them.")

# ------------------------------------------------------------------ careers
with tab_car:
    uids = tuple(sorted(d.player_uid))
    pll, six, nll, bio = careers(uids, mtime)
    box = C.pbox()
    reg = pll[pll.competition_type != "post"]
    summ = pd.DataFrame({"player_uid": d.player_uid, "Player": d.player, "Pos": d.pos})

    def agg(df, gp="gp", g="g", a="a"):
        x = df.groupby("player_uid").agg(gp=(gp, "sum"), g=(g, "sum"), a=(a, "sum"))
        return x

    pl = agg(pll); cs = agg(six[six.competition == "PLL Championship Series"].assign(gp=1))
    it = agg(six[six.competition != "PLL Championship Series"].assign(gp=1)); nl = agg(nll)
    for pre, x in (("pll", pl), ("cs", cs), ("intl", it), ("nll", nl)):
        summ = summ.merge(x.add_prefix(pre + "_"), left_on="player_uid", right_index=True, how="left")
        summ[f"{pre}_ppg"] = (summ[f"{pre}_g"] + summ[f"{pre}_a"]) / summ[f"{pre}_gp"]
    if box is not None and len(box):
        gb = box.groupby("player_uid").agg(glg_gp=("g", "size"), glg_g=("g", "sum"), glg_a=("a", "sum"))
        summ = summ.merge(gb, left_on="player_uid", right_index=True, how="left")
    gcols = [c_ for c_ in summ.columns if c_.endswith(("_gp", "_g", "_a"))]
    summ[gcols] = summ[gcols].fillna(0)
    view = st.segmented_control("Show", ["Summary", "Player profile"], default="Summary", key="car_view",
                                label_visibility="collapsed") or "Summary"
    if view == "Summary":
        st.caption("Career totals by competition (PLL = 10v10 field, regular + playoffs, 2019-26; Champ Series = PLL sixes; "
                   "International sixes = World Lacrosse / PALA / EuroLax events; NLL = box, 2018-26). P/G = points per game.")
        cfg = {"player_uid": None, "Pos": st.column_config.TextColumn(width="small")}
        for pre, lbl in (("pll", "PLL"), ("cs", "CS"), ("intl", "Intl 6s"), ("nll", "NLL"), ("glg", "GLG")):
            if f"{pre}_gp" not in summ:
                continue
            cfg |= {f"{pre}_gp": st.column_config.NumberColumn(f"{lbl} GP", format="%d"),
                    f"{pre}_g": st.column_config.NumberColumn(f"{lbl} G", format="%d"),
                    f"{pre}_a": st.column_config.NumberColumn(f"{lbl} A", format="%d")}
            if f"{pre}_ppg" in summ:
                cfg[f"{pre}_ppg"] = st.column_config.NumberColumn(f"{lbl} P/G", format="%.2f")
        st.dataframe(summ.sort_values(["Pos", "Player"], key=lambda s: s.eq("G") if s.name == "Pos" else s), hide_index=True,
                     width="stretch", height=min(42 + 35 * len(summ), 520), column_config=cfg)
    else:
        names = d.sort_values(["depth_rank", "player"]).player.tolist()
        who = st.selectbox("Player", names, key=f"car_p_{team}")
        r = d[d.player == who].iloc[0]
        u = r.player_uid
        b = bio[bio.player_uid == u]
        b = b.iloc[0] if len(b) else None
        age = None
        if b is not None and pd.notna(b.dob):
            dob = pd.Timestamp(b.dob).date(); t0 = date(2026, 12, 8)
            age = t0.year - dob.year - ((t0.month, t0.day) < (dob.month, dob.day))
        bits = [f"#{int(b.jersey)}" if b is not None and pd.notna(b.jersey) else None, r.pos,
                f"age {age}" if age else None, b.hometown if b is not None and pd.notna(b.hometown) else None,
                (b.college if pd.notna(b.college) else b.glg_college) if b is not None else None,
                b.pro_teams if b is not None and isinstance(b.pro_teams, str) and b.pro_teams else None]
        st.markdown(f"### {who}")
        st.markdown("<div class='dc-bio'>" + " · ".join(str(x) for x in bits if x and str(x) != "nan") + "</div>", unsafe_allow_html=True)
        s_ = summ[summ.player_uid == u].iloc[0]
        status_ = "OUT" if not r.active else ("Goalie" if r.pos == "G" else ("Dresses" if r.dressed_default else "Sits"))
        k = st.columns(5)
        k[0].metric("GLG spot", "–" if pd.isna(r.depth_rank) else f"{int(r.depth_rank)} · {status_}")
        k[1].metric("Projected goal share", ("–" if r.pos == "G" else f"{r.game_g:.1%}" if r.game_g > 0 else "Sits · 0%"),
                    None if r.pos == "G" or pd.isna(r.base_g) else f"{(r.game_g - r.base_g) * 100:+.1f} pp vs model",
                    delta_color="normal" if r.pos != "G" else "off")
        k[2].metric("PLL field", f"{int(s_.pll_gp)} GP", f"{s_.pll_ppg:.2f} P/G" if s_.pll_gp else None, delta_color="off")
        k[3].metric("Sixes (CS + intl)", f"{int(s_.cs_gp + s_.intl_gp)} GP",
                    f"{(s_.cs_g + s_.intl_g + s_.cs_a + s_.intl_a) / (s_.cs_gp + s_.intl_gp):.2f} P/G" if s_.cs_gp + s_.intl_gp else None,
                    delta_color="off")
        k[4].metric("NLL", f"{int(s_.nll_gp)} GP", f"{s_.nll_ppg:.2f} P/G" if s_.nll_gp else None, delta_color="off")
        st.caption(f"Model rating source: **{r.prior_kind}** · rating {r.talent_g:.2f} G / {r.talent_a:.2f} A per game at "
                   "Championship Series scale" if r.pos != "G" else "Goalies are not differentiated (no measurable sixes signal).")

        p_ = pll[pll.player_uid == u]; s6 = six[six.player_uid == u]; n_ = nll[nll.player_uid == u]
        trend = pd.concat([
            p_.groupby("season").agg(gp=("gp", "sum"), g=("g", "sum"), a=("a", "sum")).assign(lg="PLL field"),
            n_.groupby("season").agg(gp=("gp", "sum"), g=("g", "sum"), a=("a", "sum")).assign(lg="NLL"),
            s6.assign(season=pd.to_datetime(s6.date).dt.year, gp=1).groupby("season").agg(gp=("gp", "sum"), g=("g", "sum"),
                                                                                       a=("a", "sum")).assign(lg="Sixes")])
        if len(trend) and r.pos != "G":
            trend = trend.reset_index().assign(ppg=lambda x: (x.g + x.a) / x.gp)
            fig = go.Figure()
            for lg, c_ in (("PLL field", C.COLOR[team]), ("Sixes", "#F59E0B"), ("NLL", "#64748B")):
                t_ = trend[trend.lg == lg]
                if len(t_):
                    fig.add_scatter(x=t_.season, y=t_.ppg, mode="lines+markers", name=lg, line=dict(color=c_, width=2.5),
                                    customdata=t_[["gp", "g", "a"]], marker=dict(size=8),
                                    hovertemplate=lg + " %{x}: %{y:.2f} P/G<br>%{customdata[0]} GP, %{customdata[1]} G, %{customdata[2]} A<extra></extra>")
            C.fig_layout(fig, 300, "Points per game by season", legend_below=True, xaxis_dtick=1)
            st.plotly_chart(fig, width="stretch")

        t1, t2, t3 = st.tabs([f"Sixes games ({len(s6)})", f"PLL field ({int(p_.gp.sum())} GP)", f"NLL ({int(n_.gp.sum())} GP)"])
        with t1:
            if s6.empty:
                st.caption("No sixes games on record (Championship Series or international).")
            else:
                gl = s6.assign(Result=[f"{'W' if a > b_ else 'L' if a < b_ else 'T'} {int(a)}-{int(b_)}" for a, b_ in zip(s6.team_g, s6.team_ga)],
                               share=s6.g / s6.team_g.replace(0, np.nan))
                cols = ["date", "event", "team", "opp", "Result", "g", "a", "share", "sh", "gb", "ct"] + (["sv", "ga"] if r.pos == "G" else [])
                st.dataframe(gl[cols].iloc[::-1], hide_index=True, width="stretch",
                             column_config={"date": st.column_config.DateColumn("Date"), "event": "Event", "team": "Team", "opp": "Opp",
                                            "g": st.column_config.NumberColumn("G", format="%d"),
                                            "a": st.column_config.NumberColumn("A", format="%d"),
                                            "share": st.column_config.NumberColumn("Team goal share", format="percent"),
                                            "sh": st.column_config.NumberColumn("Shots", format="%d"),
                                            "gb": st.column_config.NumberColumn("GB", format="%d"),
                                            "ct": st.column_config.NumberColumn("CT", format="%d"),
                                            "sv": st.column_config.NumberColumn("Saves", format="%d"),
                                            "ga": st.column_config.NumberColumn("GA", format="%d")})
                ev = s6.groupby("event").agg(GP=("g", "size"), G=("g", "sum"), A=("a", "sum"), team_g=("team_g", "sum")).reset_index()
                ev["share"] = ev.G / ev.team_g
                st.caption("By event: " + " · ".join(f"{x.event}: {x.GP} GP, {x.G} G, {x.A} A ({x.share:.0%} of team goals)"
                                                       for x in ev.itertuples()))
        with t2:
            if p_.empty:
                st.caption("No PLL field games on record.")
            else:
                ps = p_.groupby(["season", "competition_type"]).agg(team=("team", lambda s: "/".join(sorted(set(s)))), gp=("gp", "sum"),
                                                                    g=("g", "sum"), g2=("g2", "sum"), a=("a", "sum"), pts=("pts", "sum"),
                                                                    sh=("sh", "sum"), gb=("gb", "sum"), ct=("ct", "sum"),
                                                                    sv=("sv", "sum"), ga=("ga", "sum")).reset_index()
                ps["ppg"] = ps.pts / ps.gp
                cols = ["season", "competition_type", "team", "gp", "g", "g2", "a", "pts", "ppg", "sh", "gb", "ct"] + (["sv", "ga"] if r.pos == "G" else [])
                st.dataframe(ps[cols].iloc[::-1], hide_index=True, width="stretch",
                             column_config={"season": st.column_config.NumberColumn("Season", format="%d"), "competition_type": "Type",
                                            "team": "Team", "gp": "GP", "g": "G", "g2": "2pt G", "a": "A", "pts": "Pts",
                                            "ppg": st.column_config.NumberColumn("Pts/G", format="%.2f"), "sh": "Shots",
                                            "gb": "GB", "ct": "CT", "sv": "Saves", "ga": "GA"})
        with t3:
            if n_.empty:
                st.caption("No NLL seasons on record.")
            else:
                n2 = n_.assign(ppg=n_.pts / n_.gp.replace(0, np.nan))
                cols = ["season", "stage", "team", "gp", "g", "a", "pts", "ppg", "lb", "ct"] + (["sv", "sv_pct"] if r.pos == "G" else [])
                st.dataframe(n2[cols].iloc[::-1], hide_index=True, width="stretch",
                             column_config={"season": "Season", "stage": "Stage", "team": "Team", "gp": "GP", "g": "G", "a": "A",
                                            "pts": "Pts", "ppg": st.column_config.NumberColumn("Pts/G", format="%.2f"),
                                            "lb": "LB", "ct": "CT", "sv": "Saves",
                                            "sv_pct": st.column_config.NumberColumn("Sv%", format="%.3f")})

# ------------------------------------------------------------------ method
with tab_how:
    st.markdown("""
No minutes or time-on-field exist in any source (PLL, NLL or sixes), so usage is measured instead: club touch share (time on the
ball), shot share and defensive involvement, plus each player's sixes and national-team record.

**How usage enters the projections:**
- **Club touch share is in the model.** On 146 Championship Series player-events it adds to the scoring rating when predicting a
  player's sixes goal share: R² 0.607 → 0.624, p = 0.013, weights 0.754 × rating + 0.449 × usage. At Pan-Am, club usage predicted
  national-team share better than the scoring rating (shot share R² 0.36, touch share 0.28, rating 0.21; n = 16).
- **National-team role.** The club signal is shrunk ×0.62 toward the team average (the Pan-Am attenuation); each player's own
  national-team sixes games then update it.
- **Default order** = expected sixes usage from the Championship Series usage model: 0.69 × rating share + 0.10 × club touch share.
  Experience and age were tested and add nothing (p = 0.76 and 0.26).
- **Moving a player** changes his goal and assist share by 0.5 × 0.573 × (usage at the new spot − usage at the model spot), then
  shares are renormalised within the team. Usage by spot is the measured CS curve 18, 15, 13, 12, 10, 9, 8, 6, 4, 3, 2%; 0.573 is
  the measured value of usage for scoring share (n = 142); ½ because a rank is an assumption, not observed usage. Moving 3rd → 6th
  costs about 1.3 points of goal share. Players not on a saved order (e.g. a roster change after saving) go to the bottom.
- **Usage override** moves shares by 0.573 × (your usage − model usage) at full weight, because it is an explicit usage figure.
- **OUT** removes the player from every game; his share is re-spread over teammates. For a single game, use Game Center → Lineups.
- **Learning from GLG games.** Once a team has played, each player's share of his team's touches in those games
  updates his usage and his goal / assist shares, with weights fitted on the Championship Series (505 player-games:
  next-game goal share = 0.73 × pre-event rating share + 0.36 × observed touch share, as deviations from an even split;
  assists 0.73 / 0.47; usage = 0.27 × model usage + 0.80 × observed touch share, R² 0.46 → 0.72). One game's touch share is
  very stable (split-half r 0.88) while goal share is noisy (0.53), so touches move projections more than goals do.
  Shot share is the fallback when touches are missing. Players who sat their team's last game go below everyone who
  played it (sixes history: played → plays next 96%, sat → 54%).
- **12-player rule.** World Lacrosse Rule 3.1.1 allows 12 per game including goalies; rosters have 13, so spot 11 sits by default.
- **Display only:** shot share and GB + CT per game are context, not tested predictors. Players with no PLL touch data (non-pros,
  NLL-only, pre-2022) use their rating only.
""")

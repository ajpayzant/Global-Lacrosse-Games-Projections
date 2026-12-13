"""Shared state for the GLG app: settings, display preferences, overrides, cached model + simulations,
pricing helpers and UI components."""
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from glg import engine as E  # noqa: E402
from glg import store as S  # noqa: E402
from glg import prematch as PM  # noqa: E402

GLG = ROOT / "data" / "glg"
RES_NAME, PBOX_NAME = "glg_results.csv", "glg_player_games.csv"     # stored via glg.store (local files or Gist)
NATIONS = E.NATIONS
COLOR = {"USA": "#1F3A93", "Canada": "#D52B1E", "Haudenosaunee": "#6B3FA0", "Australia": "#0E8A4F"}
# player prop lines shown in the app: up to 7+ goals (over 6.5), 5+ assists, 9+ points (over 8.5)
PROP_LINES = {"Goals": [x + 0.5 for x in range(7)], "Assists": [x + 0.5 for x in range(5)], "Points": [x + 0.5 for x in range(9)]}
ABBR = {"USA": "USA", "Canada": "CAN", "Haudenosaunee": "HAU", "Australia": "AUS"}

CSS = """
<style>
/* Theme-agnostic: neutrals are mixed from the active text colour (currentColor) and accents are translucent, so
   every custom card follows the light or dark palette in .streamlit/config.toml. */
:root {--glg-blue:#0B5FFF;}
.block-container {padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1500px;}
h1 {font-weight: 750; letter-spacing: -0.02em; margin-bottom: .2rem;}
h2, h3 {font-weight: 680; letter-spacing: -0.01em;}
[data-testid="stSidebar"] h2 {color:#3B7BFF; font-size:1.25rem; margin-bottom:0;}
[data-testid="stSidebar"] h4 {opacity:.75; font-size:.78rem; text-transform:uppercase; letter-spacing:.08em; margin:1rem 0 .3rem;}
[data-testid="stSidebar"] [data-testid="stExpander"] {border-radius:10px;}
.glg-sub {opacity:.68; font-size:.92rem; margin-bottom:1rem;}
.card, .mkt {background: color-mix(in srgb, currentColor 3%, transparent); border:1px solid color-mix(in srgb, currentColor 13%, transparent);
        border-radius:14px; box-shadow:0 1px 2px rgba(15,23,42,.05);}
.card {padding:18px 22px;}
.match {display:flex; align-items:center; justify-content:space-between; gap:16px;}
.team {display:flex; align-items:center; gap:12px; font-size:1.35rem; font-weight:700;}
.badge {display:inline-flex; align-items:center; justify-content:center; width:46px; height:46px; border-radius:12px;
        color:#fff; font-weight:800; font-size:.85rem; letter-spacing:.04em; box-shadow:0 0 0 1px rgba(255,255,255,.12);}
.score {font-size:2.1rem; font-weight:800; text-align:center; line-height:1;}
.score small {display:block; font-size:.75rem; font-weight:600; opacity:.6; margin-top:6px; letter-spacing:.06em;}
.bar {display:flex; height:10px; border-radius:6px; overflow:hidden; margin-top:14px;}
.bar div {height:100%;}
.barlbl {display:flex; justify-content:space-between; font-size:.8rem; opacity:.75; margin-top:4px;}
.kpis {display:grid; grid-template-columns:repeat(5,1fr); gap:12px; margin-top:14px;}
@media (max-width: 900px) { .kpis {grid-template-columns:repeat(2,1fr) !important;} .match {flex-wrap:wrap;} }
.kpi {background: color-mix(in srgb, currentColor 5%, transparent); border:1px solid color-mix(in srgb, currentColor 12%, transparent);
      border-radius:10px; padding:10px 14px;}
.kpi .l {font-size:.72rem; opacity:.62; text-transform:uppercase; letter-spacing:.06em; font-weight:650;}
.kpi .v {font-size:1.25rem; font-weight:750; margin-top:2px;}
.kpi .s, .kpi .v span {font-size:.78rem; opacity:.75;}
.pill {display:inline-block; padding:2px 9px; border-radius:999px; font-size:.75rem; font-weight:650; color:#fff;}
.note {font-size:.8rem; opacity:.7;}
.glg-ok {border-left:6px solid #16A34A !important; background: rgba(22,163,74,.10) !important;}
.glg-ok b.t {color:#16A34A;}
.glg-info {background: rgba(34,197,94,.09); border:1px solid rgba(34,197,94,.30); border-radius:8px; padding:6px 9px; font-size:.8rem;}
/* ---- odds board ---- */
.mkt {padding:14px 16px; height:100%;}
.mkt .t {font-size:.74rem; font-weight:700; opacity:.62; text-transform:uppercase; letter-spacing:.07em; margin-bottom:10px;}
.tiles {display:grid; gap:10px;}
.tile {border:1px solid color-mix(in srgb, currentColor 12%, transparent); border-radius:10px; padding:10px 12px;
       background: color-mix(in srgb, currentColor 4%, transparent); position:relative; overflow:hidden;}
.tile .sel {font-size:.9rem; font-weight:650; display:flex; align-items:center; gap:8px;}
.tile .px {display:flex; align-items:baseline; gap:10px; margin-top:6px;}
.tile .fair {font-size:1.35rem; font-weight:800;}
.tile .book {font-size:1.0rem; font-weight:700; color:#3B7BFF;}
.tile .lbl {font-size:.66rem; opacity:.6; text-transform:uppercase; letter-spacing:.06em; margin-right:2px;}
.tile .tp {font-size:.78rem; opacity:.72; margin-top:2px;}
.tile .pbar {position:absolute; left:0; bottom:0; height:4px; background:#3B7BFF; opacity:.55;}
.dot {display:inline-block; width:10px; height:10px; border-radius:3px;}
</style>
"""


def page(title, subtitle=None):
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f"# {title}")
    if subtitle:
        st.markdown(f"<div class='glg-sub'>{subtitle}</div>", unsafe_allow_html=True)


def badge(nation, size=46):
    return (f"<span class='badge' style='background:{COLOR.get(nation, '#334155')};width:{size}px;height:{size}px'>"
            f"{ABBR.get(nation, nation[:3].upper())}</span>")


# ------------------------------------------------------------------ data access
def schedule():
    s = pd.read_csv(GLG / "glg_mens_schedule.csv")
    s["home"] = s.home_team.map(lambda x: E.ALIAS.get(x, x))
    s["away"] = s.away_team.map(lambda x: E.ALIAS.get(x, x))
    r = S.read_csv(RES_NAME)
    if r is not None and len(r):
        r = r.set_index("game_number")
        for c in ("home", "away"):
            s[c] = [r[c].get(g, x) if x == "TBD" and isinstance(r[c].get(g, None), str) else x for g, x in zip(s.game_number, s[c])]
    s["stage_lbl"] = s.stage.str.extract(r"\((.*)\)")[0].fillna(s.stage)
    return s


def results():
    r = S.read_csv(RES_NAME)
    if r is not None and len(r):
        return r[r.home_goals.notna() & r.away_goals.notna() & (r.home != "TBD")].copy()
    return pd.DataFrame(columns=["game_number", "date", "home", "away", "home_goals", "away_goals"])


def pbox():
    return S.read_csv(PBOX_NAME)


# ------------------------------------------------------------------ sidebar
def sidebar():
    """Global controls. Returns (settings, display) where display has view / odds / price / margins."""
    sb = st.sidebar
    sb.markdown("## 🥍 GLG Sixes")
    sb.caption("Men's · Dec 8–13 2026 · The St. James")
    ss = st.session_state

    def keep(key, default):
        """Widget value that survives page switches: widget key 'w_<key>' mirrored into session key '<key>'."""
        ss.setdefault(key, default)
        ss[f"w_{key}"] = ss[key]

        def _sync():
            ss[key] = ss[f"w_{key}"]
        return dict(key=f"w_{key}", on_change=_sync)
    sb.markdown("#### Display")
    view = sb.segmented_control("Mode", ["Projections", "Prices"], label_visibility="collapsed", **keep("view", "Projections")) or "Projections"
    odds = sb.segmented_control("Odds format", ["American", "Decimal", "Prob"], **keep("odds", "American")) or "American"
    if ss.get("price") in ("Margined", "Fair + Margined"):
        ss["price"] = ss["price"].replace("Margined", "Book")
    price = sb.segmented_control("Price", ["Fair", "Book", "Fair + Book"], **keep("price", "Fair + Book")) or "Fair + Book"
    with sb.expander("Margins", expanded=False):
        pct = st.number_input("Regulation 3-way %", 0.0, 20.0, step=0.5, **keep("m_game", 4.5),
                              help="Margin on the regulation 3-way only. Moneyline, spread and total use the DK curve.") / 100
        m = {"game": E.DKMargin(), "game3": pct,
             "props": E.PropMargin(st.number_input("Player props extra %", 0.0, 30.0, step=0.5, **keep("m_props_x", 0.0),
                                                   help="Props are priced one-way: each selection at DK's price for the same bet "
                                                        "(2+ goals = over 1.5), plus this extra % on top.") / 100),
             "prop_lean": st.number_input("Player props over lean %", 0.0, 30.0, step=1.0, **keep("m_lean", 10.0),
                                          help="Raises each player's expected goals / assists / points by up to this % before the "
                                               "margin, for book prices only (fair prices stay the model's). Tapered by the odds: "
                                               "none when the true chance is 50%+ (1+, usually 2+), full at 25% or less (the "
                                               "long shots), phased in between. Over-only props: "
                                               "leaning high protects against under-projecting stars. Data check (Nov 2026): "
                                               "model about 10-13% low on USA Pan-Am goal shares and 5+ goal games.") / 100,
             "futures": st.number_input("Team futures %", 0.0, 60.0, step=1.0, **keep("m_fut", 15.0)) / 100,
             "player_futures": st.number_input("Player futures % (top scorer etc.)", 0.0, 80.0, step=1.0, **keep("m_pfut3", 5.0)) / 100,
             "max_odds": st.number_input("Max price (American, outrights)", 1000, 100000, step=500, **keep("m_max", 25000)),
             "leader_stress": st.number_input("Top scorer / points: projection stress %", 0.0, 50.0, step=5.0,
                                              **keep("m_lstress2", 18.0),
                                              help="Book prices only: each player is priced as if his own tournament "
                                                   "projection were this % higher (others unchanged). Protects against "
                                                   "projection error; a +10% re-rating moved a player's top-scorer chance "
                                                   "x1.4-1.6.") / 100,
             "leader_flat": st.number_input("Top scorer / points: flatten", 0.5, 1.5, step=0.05, **keep("m_lflat", 0.70),
                                            help="After the stress: book prob ~ prob ^ this, renormalised. Below 1 moves "
                                                 "price from the favourites to the next tier; 1 = off; above 1 favours "
                                                 "the favourites.")}
        st.caption("Two-way game lines (ML, spread, total) use DraftKings' margin curve: 30-cent line near even, ~6% hold to -500, "
                   "tapering on bigger favourites. Game lines % applies to the regulation 3-way. "
                   "Player props are one-way: each selection at DK's price for the same bet, plus the extra %, after the over lean. "
                   "Power method: book p = p^k, k set so each market sums to 1 + margin (more margin on longshots). "
                   "Outright prices are capped at the max price; true probabilities are never changed.")
    with sb.expander("Model settings", expanded=False):
        env = st.slider("Pre-GLG goals / team", 12.0, 20.0, step=0.25, **keep("s_env", 16.0),
                        help="Championship Series ≈ 18.9 · elite international ≈ 14–16 · completed GLG games update it")
        ssd = st.slider("Team strength uncertainty", 0.0, 0.30, step=0.01, **keep("s_sd", 0.10))
        kr = st.slider("Results credibility k (higher = trust talent more)", 1.0, 12.0, step=0.5, **keep("s_kr", 4.0))
        ww = st.slider("2023 Worlds weight", 0.0, 2.0, step=0.1, **keep("s_ww", 1.0))
        ku = st.slider("Sixes-evidence shrinkage k (pros)", 4.0, 24.0, step=1.0, **keep("s_ku", 12.0))
        sims = st.select_slider("Simulations", [5000, 10000, 20000, 40000], **keep("s_n", 20000))
        if st.button("Reset model settings"):
            for k_ in ("s_env", "s_sd", "s_kr", "s_ww", "s_ku", "s_n"):
                ss.pop(k_, None)
            st.rerun()
    sb.caption(f"Saved data: {'GitHub Gist (cloud)' if S.backend() == 'gist' else 'local files'}")
    _r, _b, _ls = results(), pbox(), S.read_json("live_status.json", None)
    _fin = ", ".join(f"G{int(x.game_number)} {ABBR.get(x.home, x.home)} {int(x.home_goals)}-{int(x.away_goals)} {ABBR.get(x.away, x.away)}"
                     for x in _r.itertuples()) if len(_r) else "none yet"
    sb.markdown(f"<div class='glg-info'>"
                f"<b>GLG results in model:</b> {_fin}<br>Player box rows: {0 if _b is None else len(_b)}"
                + (f"<br>Last update: {_ls.get('synced_utc', '?')[:16].replace('T', ' ')} UTC" if _ls else "") + "</div>",
                unsafe_allow_html=True)
    ov = E.load_overrides()
    if ov.get("env_goals"):
        sb.warning(f"Scoring environment forced to {float(ov['env_goals']):.2f} goals/team (Ratings & Overrides): "
                   "the pre-GLG slider and GLG results do not move it.")
    n_ov = sum(len(v) if isinstance(v, dict) else 1 for k_, v in ov.items() if v)
    if n_ov:
        sb.warning(f"{n_ov} manual override(s) active")
    settings = dict(env_goals_prior=env, strength_sd=ssd, k_results=kr, worlds_weight=ww, k_update=ku,
                    n_sims=int(sims), overrides=ov)
    prematch_sync()
    return settings, dict(view=view, odds=odds, price=price, margins=m)


def _raw_results_key():
    """Raw results file (incl. semi / final matchups with no score yet), so caches refresh when matchups are filled."""
    r = S.read_csv(RES_NAME)
    return "" if r is None else r.to_json()


def _keys(settings):
    r, b = results(), pbox()
    return json.dumps(settings, sort_keys=True), (r.to_json() if len(r) else ""), (b.to_json() if b is not None else "")


@st.cache_data(show_spinner="Rating players and teams…")
def _model(sk, rk, bk):
    s = E.Settings(**json.loads(sk))
    return E.run(s, pd.read_json(io.StringIO(rk)) if rk else None, pd.read_json(io.StringIO(bk)) if bk else None)


def model(settings):
    return _model(*_keys(settings))


def _order_key(g):
    """(date, local start time) of a game number, to know which games were played before another."""
    s = pd.read_csv(GLG / "glg_mens_schedule.csv").set_index("game_number")
    return (str(s.loc[int(g), "date"]), str(s.loc[int(g), "local_time_ET"])) if int(g) in s.index else ("9999", "99")


def _keys_before(settings, game_number):
    """Cache keys for the model as it stood before `game_number` started: only results and box scores of games
    played earlier (same overrides and settings as now)."""
    r, b = results(), pbox()
    k0 = _order_key(game_number)
    if len(r):
        r = r[[_order_key(g) < k0 for g in r.game_number]]
    if b is not None and len(b):
        b = b[[_order_key(g) < k0 for g in b.game_number]]
    return json.dumps(settings, sort_keys=True), (r.to_json() if len(r) else ""), (b.to_json() if b is not None and len(b) else "")


def model_before(settings, game_number):
    """Player / team model with only the data available before this game (pre-match projection)."""
    return _model(*_keys_before(settings, game_number))


def game_before(settings, home, away, game_number):
    """The game simulated with the pre-match model: what the tool projected before this game's data came in."""
    return _game(*_keys_before(settings, game_number), home, away, game_number)


@st.cache_data(show_spinner="Simulating…", max_entries=64)
def _game(sk, rk, bk, home, away, game_number):
    s = E.Settings(**json.loads(sk))
    P, T, env, _ = _model(sk, rk, bk)
    return E.game_with_players(T, P, env, s, home, away, game_number)


def game(settings, home, away, game_number=None):
    return _game(*_keys(settings), home, away, game_number)


def swap_sim(sim):
    """Same simulation viewed from the other side (display only)."""
    s = dict(sim)
    for x, y in (("home", "away"), ("gh", "ga"), ("reg_h", "reg_a"), ("home_uids", "away_uids"),
                 ("home_goals", "away_goals"), ("home_assists", "away_assists")):
        s[x], s[y] = sim[y], sim[x]
    return s


@st.cache_data(show_spinner="Simulating tournament…")
def _tourn(sk, rk, bk, raw_key=""):
    s = E.Settings(**json.loads(sk))
    P, T, env, _ = _model(sk, rk, bk)
    return E.tournament(T, P, env, s, schedule(), pd.read_json(io.StringIO(rk)) if rk else None,
                        glg_player_games=pd.read_json(io.StringIO(bk)) if bk else None)


def tournament(settings):
    return _tourn(*_keys(settings), _raw_results_key())


# ------------------------------------------------------------------ pre-match freeze (glg/prematch.py)
def prematch_sync(window_h=PM.WINDOW_H, force=False):
    """Freeze the canonical pre-match projection of games kicking off soon (re-frozen while inputs change, locked at
    kick-off), and back-fill a reconstructed record for finished games that have none. Cheap when nothing changed."""
    try:
        sch, res, box = schedule(), results(), pbox()
        ov = E.load_overrides()
        sk = json.dumps(PM.canonical_settings(ov), sort_keys=True)
        cur = PM.records()
        finals = set(res.game_number.astype(int)) if len(res) else set()
        todo = [(gn, h, a, "app") for gn, h, a in PM.due_games(sch, finals, window_h=window_h if not force else 24 * 14)]
        rr = res.set_index("game_number") if len(res) else None
        for gn in sorted(finals):
            if str(gn) not in cur and gn in sch.game_number.values:
                srow = sch[sch.game_number == gn].iloc[0]
                h, a = (srow.home, srow.away) if srow.home != "TBD" else (rr.loc[gn, "home"], rr.loc[gn, "away"])
                todo.append((gn, h, a, "reconstructed"))
        new = {}
        for gn, h, a, src in todo:
            rk, bk = PM.inputs_before(gn, res, box)
            if src != "reconstructed" and cur.get(str(gn), {}).get("key") == PM.input_hash(sk, rk, bk, h, a):
                continue
            new[str(gn)] = PM.build_record(gn, h, a, sk, rk, bk, _game(sk, rk, bk, h, a, gn), src)
        if new:
            PM.save(new)
        return new
    except Exception as e:            # never block a page on the freeze
        st.session_state["prematch_err"] = repr(e)
        return {}


def prematch_record(game_number):
    return PM.record(game_number) if game_number is not None else None


def prematch_game(rec):
    """(sim, P, T) rebuilt from a frozen record's exact inputs (same seed -> the same simulation)."""
    sk = PM.frozen_settings(rec["sk"])      # pins the engine values the record was made with
    sim = _game(sk, rec["rk"], rec["bk"], rec["home"], rec["away"], rec["game_number"])
    P_, T_, *_ = _model(sk, rec["rk"], rec["bk"])
    return sim, P_, T_


# ------------------------------------------------------------------ pricing
def margin_label(margin):
    if isinstance(margin, E.PropMargin):
        return f"one-way DK prices{f' + {float(margin):.1%}' if float(margin) else ''}"
    return "the DK margin curve" if isinstance(margin, E.DKMargin) else f"{margin:.1%} (power method)"


def fmt_odds(p, mode):
    p = float(np.clip(p, 1e-4, 0.9999))
    if mode == "Decimal":
        return f"{1 / p:.2f}"
    if mode == "Prob":
        return f"{p:.1%}"
    return E.fmt_american(p)


def price_fields(p, disp, margin, book_p=None):
    """Columns for one selection given display prefs. book_p = pre-computed margined prob (multi-way markets)."""
    bp = float(book_p) if book_p is not None else float(E.margined([p], margin)[0])
    out = {"True %": float(p)}
    if disp["price"] in ("Fair", "Fair + Book"):
        out["Fair"] = fmt_odds(p, disp["odds"])
    if disp["price"] in ("Book", "Fair + Book"):
        out["Book"] = fmt_odds(bp, disp["odds"])
    return out


def prop_fields(x, line, disp, margin, lean):
    """Over and under price columns for a player prop: fair from the simulation, book from the leaned over prob."""
    p = float((np.asarray(x) > line).mean())
    pl = E.lean_over_prob(x, line, lean)
    fo = price_fields(p, disp, margin, float(E.margined([pl], margin)[0]))
    fu = price_fields(1 - p, disp, margin, float(E.margined([1 - pl], margin)[0]))
    return p, fo, fu


def game_markets(sim, disp, margin, margin3=None):
    margin3 = margin if margin3 is None else margin3
    gh, ga, h, a = sim["gh"], sim["ga"], sim["home"], sim["away"]
    m, tot = gh - ga, gh + ga
    sp, tl = E.main_lines(sim)
    rows = []

    def two(market, s1, p1, s2):
        rows.append({"Market": market, "Selection": s1, **price_fields(p1, disp, margin)})
        rows.append({"Market": market, "Selection": s2, **price_fields(1 - p1, disp, margin)})
    two("Moneyline", h, (gh > ga).mean(), a)
    for L in E.spread_ladder(sim):
        two("Spread ★" if L == sp else "Spread", f"{h} {L:+.1f}", (m + L > 0).mean(), f"{a} {-L:+.1f}")
    for L in sorted({tl - 2, tl - 1, tl, tl + 1, tl + 2}):
        two("Total ★" if L == tl else "Total", f"Over {L}", (tot > L).mean(), f"Under {L}")
    for g_, nm in ((gh, h), (ga, a)):
        L = float(np.round(np.median(g_))) + 0.5
        two(f"{nm} team total", f"Over {L}", (g_ > L).mean(), f"Under {L}")
    rh, ra = sim["reg_h"], sim["reg_a"]
    probs = [(rh > ra).mean(), (rh == ra).mean(), (ra > rh).mean()]
    book = E.power_margin(probs, margin3)
    for sel, p, b in zip((f"{h} in regulation", "Tied after regulation", f"{a} in regulation"), probs, book):
        rows.append({"Market": "Regulation 3-way", "Selection": sel, **price_fields(p, disp, margin3, b)})
    return pd.DataFrame(rows)


def reorder_by_moves(current_order, old_rank, new_rank):
    """Depth-chart 'move' semantics. current_order: uids top->bottom. old_rank/new_rank: {uid: rank}.
    Each player whose rank was edited is moved to that position (others shift by one); untouched players keep
    their relative order. Several moves are applied from the top rank down. Returns the new uid order."""
    order = list(current_order)
    moved = sorted((u for u in order if int(new_rank[u]) != int(old_rank[u])), key=lambda u: int(new_rank[u]))
    for u in moved:
        order.remove(u)
    for u in moved:
        order.insert(max(0, min(int(new_rank[u]) - 1, len(order))), u)
    return order


def is_dark():
    """Active theme from the browser (st.context.theme). It can lag one rerun right after a switch."""
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def ink():
    """Chart ink colour (text / reference lines) for the active theme."""
    return "#E5E5E7" if is_dark() else "#0F172A"


def muted():
    """Neutral colour for 'off' bars in charts."""
    return "#4A4A50" if is_dark() else "#CBD5E1"


def fig_layout(fig, height, title=None, legend_below=False, **kw):
    """Consistent Plotly layout with margins sized for the title and legend (nothing clipped). Transparent
    background so the chart sits on the active light / dark theme."""
    fig.update_layout(height=height, title=dict(text=title, x=0, xanchor="left", font=dict(size=14)) if title else None,
                      margin=dict(t=56 if title else 18, b=70 if legend_below else 36, l=10, r=10),
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", font=dict(color=ink()),
                      legend=dict(orientation="h", y=-0.18, x=0) if legend_below else None, **kw)
    grid = "rgba(160,160,170,.20)"
    fig.update_xaxes(automargin=True, gridcolor=grid, zerolinecolor=grid)
    fig.update_yaxes(automargin=True, gridcolor=grid, zerolinecolor=grid)
    return fig


def tile_html(sel, p, disp, margin, book_p=None, color=None):
    """One price tile: selection, fair + margined price (per display prefs), true %, probability bar."""
    f = price_fields(p, disp, margin, book_p)
    dot = f"<span class='dot' style='background:{color}'></span>" if color else ""
    parts = []
    if "Fair" in f:
        parts.append(f"<span><span class='lbl'>fair</span><span class='fair'>{f['Fair']}</span></span>")
    if "Book" in f:
        parts.append(f"<span><span class='lbl'>book</span><span class='book'>{f['Book']}</span></span>")
    return (f"<div class='tile'><div class='sel'>{dot}{sel}</div><div class='px'>{''.join(parts)}</div>"
            f"<div class='tp'>true {p:.1%}</div><div class='pbar' style='width:{min(p, 1) * 100:.1f}%'></div></div>")


def market_card(title, tiles, cols=2):
    st.markdown(f"<div class='mkt'><div class='t'>{title}</div><div class='tiles' style='grid-template-columns:repeat({cols},1fr)'>"
                + "".join(tiles) + "</div></div>", unsafe_allow_html=True)


def style_prices(df):
    return df.style.format({"True %": "{:.1%}"}, na_rep="")


# ------------------------------------------------------------------ components
def match_card(h, a, g, sp, tl, final=None):
    ph = g["p_home"]
    fin = f"<div class='note' style='text-align:center;margin-top:6px'>FINAL {final}</div>" if final else ""
    st.markdown(f"""
<div class='card'>
  <div class='match'>
    <div class='team'>{badge(h)} {h}</div>
    <div class='score'>{g['exp_home']:.1f} – {g['exp_away']:.1f}<small>PROJECTED SCORE</small></div>
    <div class='team' style='flex-direction:row-reverse'>{badge(a)} {a}</div>
  </div>{fin}
  <div class='bar'><div style='width:{ph * 100:.1f}%;background:{COLOR.get(h)}'></div>
                   <div style='width:{(1 - ph) * 100:.1f}%;background:{COLOR.get(a)}'></div></div>
  <div class='barlbl'><span>{h} {ph:.1%}</span><span>{a} {1 - ph:.1%}</span></div>
  <div class='kpis'>
    <div class='kpi'><div class='l'>Spread (favourite)</div><div class='v'>{(ABBR.get(h, h) + ' ' + format(sp, '+.1f')) if sp < 0 else (ABBR.get(a, a) + ' ' + format(-sp, '+.1f'))}</div><div class='s'>median margin {g['median_margin']:+.0f} ({ABBR.get(h, h)})</div></div>
    <div class='kpi'><div class='l'>Total</div><div class='v'>{tl}</div><div class='s'>mean {g['exp_total']:.1f}</div></div>
    <div class='kpi'><div class='l'>{ABBR.get(h, h)} 80% range</div><div class='v'>{g['home_q10']:.0f}–{g['home_q90']:.0f}</div><div class='s'>goals</div></div>
    <div class='kpi'><div class='l'>{ABBR.get(a, a)} 80% range</div><div class='v'>{g['away_q10']:.0f}–{g['away_q90']:.0f}</div><div class='s'>goals</div></div>
    <div class='kpi'><div class='l'>Overtime</div><div class='v'>{g['p_ot']:.1%}</div><div class='s'>3-min periods</div></div>
  </div>
</div>""", unsafe_allow_html=True)


def pool_table():
    """Pool standings from completed pool games: GP, W-L, GF, GA, GD (seeding: wins, goal difference, goals for)."""
    sch, res = schedule(), results()
    pool = set(sch.loc[sch.stage.str.startswith("group"), "game_number"].astype(int))
    rows = {n: dict(Team=n, GP=0, W=0, L=0, GF=0, GA=0) for n in NATIONS}
    for r in res.itertuples():
        if int(r.game_number) not in pool:
            continue
        for me, op, gf, ga in ((r.home, r.away, r.home_goals, r.away_goals), (r.away, r.home, r.away_goals, r.home_goals)):
            if me in rows:
                d = rows[me]
                d["GP"] += 1
                d["W" if gf > ga else "L"] += 1
                d["GF"] += int(gf)
                d["GA"] += int(ga)
    t = pd.DataFrame(rows.values())
    t["GD"] = t.GF - t.GA
    return t.sort_values(["W", "GD", "GF"], ascending=False).reset_index(drop=True)


def standings_strip(teams=None):
    """Compact pool standings card row (with sim top-seed / title chances when the tournament sim is passed)."""
    t = pool_table()
    if not t.GP.any():
        return
    tm = teams.set_index("nation") if teams is not None else None
    cells = []
    for i, r in enumerate(t.itertuples(), 1):
        extra = (f"<div class='s'>top seed {tm.loc[r.Team, 'p_top_seed']:.0%} · title {tm.loc[r.Team, 'p_champion']:.0%}</div>"
                 if tm is not None else "")
        cells.append(f"<div class='kpi' style='border-left:5px solid {COLOR.get(r.Team)}'><div class='l'>#{i} · {r.Team}</div>"
                     f"<div class='v'>{r.W}-{r.L} <span>GD {r.GD:+d} · GF {r.GF}</span></div>"
                     f"{extra}</div>")
    st.markdown("<div class='kpis' style='grid-template-columns:repeat(4,1fr);margin:0 0 12px 0'>" + "".join(cells) + "</div>",
                unsafe_allow_html=True)


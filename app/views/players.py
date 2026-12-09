import pandas as pd
import streamlit as st

import common as C

settings, disp = C.sidebar()
P, T, env, meta = C.model(settings)
sch = C.schedule()
_res = C.results()
_done = set(_res.game_number.astype(int)) if len(_res) else set()
C.page("Player Projections", "Per-game projections for every upcoming game · ratings and where they come from")
if _done:
    st.caption("Completed games (" + ", ".join(f"G{g}" for g in sorted(_done)) + ") are not projected; their results and box "
               "scores are in the ratings. See Game Center for final scores.")

games = [r for r in sch.itertuples() if r.home != "TBD" and int(r.game_number) not in _done]   # completed games are not projected
f1, f2, f3, f4 = st.columns([1.6, 1.4, 1.4, 1.2])
gsel = f1.selectbox("Game", ["All scheduled games"] + [f"G{int(r.game_number)} · {r.home} vs {r.away}" for r in games])
teams = f2.pills("Teams", C.NATIONS, selection_mode="multi", default=C.NATIONS)
pos = f3.pills("Role", ["A", "M", "SSDM", "D"], selection_mode="multi", default=["A", "M", "SSDM", "D"])
search = f4.text_input("Search player", "", placeholder="Search…")

rows = []
PI = P.set_index("player_uid")
for r in games:
    tag = f"G{int(r.game_number)} · {r.home} vs {r.away}"
    if gsel != "All scheduled games" and gsel != tag:
        continue
    sim = C.game(settings, r.home, r.away, int(r.game_number))
    for side in ("home", "away"):
        opp = r.away if side == "home" else r.home
        G, A = sim[f"{side}_goals"], sim[f"{side}_assists"]
        for j, u in enumerate(sim[f"{side}_uids"]):
            g, a = G[:, j], A[:, j]
            rows.append({"Game": f"G{int(r.game_number)}", "Team": sim[side], "Opp": C.ABBR[opp], "Player": PI.loc[u, "player"],
                         "Role": PI.loc[u, "pos"], "G": g, "A": a})
df = pd.DataFrame(rows, columns=["Game", "Team", "Opp", "Player", "Role", "G", "A"])
if not games:
    st.info("Every scheduled game is complete. Final scores and pre-match vs actual are in Game Center; tournament results on Tournament.")
    st.stop()
df = df[df.Team.isin(teams or C.NATIONS) & df.Role.isin(pos or ["A", "M", "SSDM", "D"])]
if search:
    df = df[df.Player.str.contains(search, case=False)]

tab1, tab2 = st.tabs(["Game projections", "Ratings & data sources"])
with tab1:
    l1, l2, l3 = st.columns([2, 2, 1])

    def _full_ladder():
        st.session_state["pp_gl"], st.session_state["pp_pl"] = C.PROP_LINES["Goals"], C.PROP_LINES["Points"]
    st.session_state.setdefault("pp_gl", [1.5, 2.5])
    st.session_state.setdefault("pp_pl", [2.5, 4.5])
    gl = l1.multiselect("Goal lines (over)", C.PROP_LINES["Goals"], key="pp_gl",
                        help="Over 6.5 = 7+ goals")
    pl_ = l2.multiselect("Point lines (over)", C.PROP_LINES["Points"], key="pp_pl",
                         help="Over 8.5 = 9+ points")
    l3.button("Full ladder", help="Every goal line to 7+ and every point line to 9+", on_click=_full_ladder)
    sel = [(f"G o{L}", "g", L) for L in sorted(gl)] + [(f"Pts o{L}", "p", L) for L in sorted(pl_)]
    out = []
    m = disp["margins"]["props"]
    for r in df.itertuples():
        g, a = r.G, r.A
        pts = g + a
        row = {"Game": r.Game, "Team": C.ABBR[r.Team], "Opp": r.Opp, "Player": r.Player, "Role": r.Role,
               "G": g.mean(), "A": a.mean(), "Pts": pts.mean()}
        for lbl, kind_, L in sel:
            x = g if kind_ == "g" else pts
            if disp["view"] == "Projections":
                row[lbl] = float((x > L).mean())
            else:
                _, pf, _ = C.prop_fields(x, L, disp, m, disp["margins"]["prop_lean"])
                for k_ in ("Fair", "Book"):
                    if k_ in pf:
                        row[f"{lbl} {k_}"] = pf[k_]
        out.append(row)
    if not out:
        st.info("No players match these filters.")
        st.stop()
    o = pd.DataFrame(out).sort_values(["Pts"], ascending=False)
    fmt = {"G": "{:.2f}", "A": "{:.2f}", "Pts": "{:.2f}", **({c: "{:.0%}" for c, _, _ in sel if c in o} if disp["view"] == "Projections" else {})}
    sty = o.style.format(fmt).bar(subset=["Pts"], color="rgba(59,123,255,.35)", vmin=0)
    st.dataframe(sty, hide_index=True, width="stretch", height=760)

with tab2:
    cols = {"player": "Player", "nation": "Team", "listed_pos": "Listed", "pos": "Role", "prior_kind": "Prior source",
            "n10": "10v10 GP", "nll_gp": "NLL GP", "cs_games": "CS GP", "intl_games": "Intl GP", "glg_games": "GLG GP",
            "prior_used_g": "Prior G/gm", "talent_g": "Rating G/gm", "share_g": "Goal share", "talent_a": "Rating A/gm",
            "share_a": "Assist share", "two_pt_factor": "No-2pt adj"}
    r = P[P.nation.isin(teams or C.NATIONS)][list(cols)].rename(columns=cols)
    if search:
        r = r[r.Player.str.contains(search, case=False)]
    r = r.sort_values(["Team", "Rating G/gm"], ascending=[True, False])
    st.dataframe(r.style.format({"10v10 GP": "{:.0f}", "NLL GP": "{:.0f}", "CS GP": "{:.0f}", "Intl GP": "{:.0f}", "GLG GP": "{:.0f}",
                                 "Prior G/gm": "{:.2f}", "Rating G/gm": "{:.2f}", "Rating A/gm": "{:.2f}",
                                 "Goal share": "{:.1%}", "Assist share": "{:.1%}", "No-2pt adj": "{:.2f}"}, na_rep="–")
                 .bar(subset=["Goal share"], color="rgba(59,123,255,.35)", vmin=0),
                 hide_index=True, width="stretch", height=700)
    st.caption("Ratings: goals/assists per game at Championship Series scale (≈18.9 team goals). Role = position used by the model "
               "(defenders/SSDMs who score above their position's range are rated as the next role up). Shares decide each "
               "player's slice of simulated team goals.")

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as C

settings, disp = C.sidebar()
P, T, env, meta = C.model(settings)
teams, players, raw = C.tournament(settings)
mf, mp = disp["margins"]["futures"], disp["margins"]["props"]
mpf, cap = disp["margins"]["player_futures"], disp["margins"]["max_odds"]
C.page("Tournament", "Pool play (2 games each) → semifinals 1v4 / 2v3 → final · completed games fixed at their real scores")
st.caption("Pool standings (seeding: wins, goal difference, goals for)")
C.standings_strip(teams)

# ---------------- team futures
cc = st.columns([1.1, 1])
with cc[0]:
    st.markdown("### Team futures")
    mkt = st.segmented_control("Futures market", ["Winner", "Reach final", "Top seed"], default="Winner", label_visibility="collapsed") or "Winner"
    col = {"Winner": "p_champion", "Reach final": "p_reach_final", "Top seed": "p_top_seed"}[mkt]
    tt = teams.sort_values(col, ascending=False)
    book = C.E.book_probs(tt[col].values, mf, cap, multiway=(mkt != "Reach final"))
    rows = []
    for r, b in zip(tt.itertuples(), book):
        base = {"Team": r.nation, "Exp pool wins": r.exp_pool_wins}
        if disp["view"] == "Projections":
            rows.append({**base, "Probability": getattr(r, col)})
        else:
            rows.append({**base, **C.price_fields(getattr(r, col), disp, mf, b)})
    d = pd.DataFrame(rows)
    st.dataframe(d.style.format({"Probability": "{:.1%}", "True %": "{:.1%}", "Exp pool wins": "{:.2f}"}), hide_index=True, width="stretch")
with cc[1]:
    t = teams.sort_values("p_champion")
    fig = go.Figure()
    for col_, nm, op in (("p_champion", "Win", 1.0), ("p_reach_final", "Final", 0.45)):
        fig.add_bar(y=t.nation, x=t[col_], orientation="h", name=nm, marker_color=[C.COLOR[n] for n in t.nation], opacity=op)
    C.fig_layout(fig, 320, "Win / reach final probability", legend_below=True, barmode="overlay", xaxis_tickformat=".0%")
    st.plotly_chart(fig, width="stretch")

# ---------------- player tournament markets
st.markdown("### Player tournament markets")
f1, f2, f3 = st.columns([1.6, 1.4, 1.2])
kind = f1.segmented_control("Player market", ["Top goalscorer", "Top points", "Goals O/U", "Points O/U"], default="Top goalscorer",
                            label_visibility="collapsed") or "Top goalscorer"
tsel = f2.pills("Teams", C.NATIONS, selection_mode="multi", default=C.NATIONS, label_visibility="collapsed")
search = f3.text_input("Search", "", placeholder="Search player…", label_visibility="collapsed")
G, A, uids = raw["goals"], raw["assists"], raw["uids"]
pl = players.copy()
_bx = C.pbox()
if _bx is not None and len(_bx):
    _bk = _bx.groupby("player_uid")[["g", "a"]].sum()
    pl["banked_g"] = pl.player_uid.map(_bk.g).fillna(0)
    pl["banked_p"] = pl.player_uid.map(_bk.g + _bk.a).fillna(0)
else:
    pl["banked_g"], pl["banked_p"] = 0.0, 0.0
if kind in ("Top goalscorer", "Top points"):
    col = "p_top_goalscorer" if kind == "Top goalscorer" else "p_top_points"
    pl = pl.sort_values(col, ascending=False)
    # the whole field is one market. Book prices only: each player's own projection stress, flatten, margin, cap.
    X_ = G if kind == "Top goalscorer" else G + A
    _up = pd.Series(C.E.stressed_leader_probs(X_, disp["margins"]["leader_stress"]), index=uids)
    _q = C.E.favourite_lean(_up.reindex(pl.player_uid).values, disp["margins"]["leader_flat"])
    pl["book"] = C.E.book_probs(_q, mpf, cap)
    view = pl[pl.nation.isin(tsel or C.NATIONS)]
    if search:
        view = view[view.player.str.contains(search, case=False)]
    rows = []
    for r in view.itertuples():
        base = {"Player": r.player, "Team": C.ABBR[r.nation],
                ("Goals so far" if kind == "Top goalscorer" else "Points so far"): int(r.banked_g if kind == "Top goalscorer" else r.banked_p),
                "Exp goals (final)": r.exp_goals, "Exp points (final)": r.exp_points}
        rows.append({**base, "Probability": getattr(r, col)} if disp["view"] == "Projections"
                    else {**base, **C.price_fields(getattr(r, col), disp, mf, r.book)})
    if not rows:
        st.info("No players match these filters."); st.stop()
    d = pd.DataFrame(rows)
    st.dataframe(d.style.format({"Probability": "{:.1%}", "True %": "{:.1%}", "Exp goals (final)": "{:.1f}", "Exp points (final)": "{:.1f}"}),
                 hide_index=True, width="stretch", height=640)
    st.caption("Exp (final) = goals / points already scored at the GLG plus the simulated remaining games. "
               f"Dead heats split. Players play 3 games, or 4 if their team reaches the final. Book prices: each player "
               f"stressed +{disp['margins']['leader_stress']:.0%} on his own projection, flatten "
               f"{disp['margins']['leader_flat']:.2f}, then margin {mpf:.0%} (power method), "
               f"prices capped at +{cap:,}. 40,000 tournament simulations; true probabilities below ~0.05% are not reliable.")
else:
    X = G if kind == "Goals O/U" else G + A
    PI = P.set_index("player_uid")
    rows = []
    for j, u in enumerate(uids):
        if PI.loc[u, "nation"] not in (tsel or C.NATIONS) or (search and search.lower() not in PI.loc[u, "player"].lower()):
            continue
        x = X[:, j]
        L = float(np.floor(np.median(x))) + 0.5
        p = float((x > L).mean())
        row = {"Player": PI.loc[u, "player"], "Team": C.ABBR[PI.loc[u, "nation"]], "Expected": x.mean(), "Line": L}
        if disp["view"] == "Projections":
            row.update({"P(over)": p, "10th pct": np.percentile(x, 10), "90th pct": np.percentile(x, 90)})
        else:
            _, f_o, f_u = C.prop_fields(x, L, disp, mp, disp["margins"]["prop_lean"])
            for side, pf in (("Over", f_o), ("Under", f_u)):
                for k_ in ("Fair", "Book"):
                    if k_ in pf:
                        row[f"{side} {k_}"] = pf[k_]
        rows.append(row)
    if not rows:
        st.info("No players match these filters."); st.stop()
    d = pd.DataFrame(rows).sort_values("Expected", ascending=False)
    st.dataframe(d.style.format({"Expected": "{:.2f}", "P(over)": "{:.1%}", "10th pct": "{:.0f}", "90th pct": "{:.0f}"}),
                 hide_index=True, width="stretch", height=640)

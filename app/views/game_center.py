import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import common as C

settings, disp = C.sidebar()
P, T, env, meta = C.model(settings)
sch = C.schedule()
res = C.results()
done = res.set_index("game_number") if len(res) else None
C.page("Game Center", f"Environment {env[0]:.2f} goals/team (±{env[1]:.0%}) · {disp['view']} view")
C.standings_strip()

# ---------------- game selector
games = [r for r in sch.itertuples() if r.home != "TBD"]


def _glabel(r):
    gn_ = int(r.game_number)
    if done is not None and gn_ in done.index:
        d_ = done.loc[gn_]
        return f"✅ G{gn_} · FINAL · {d_['home']} {int(d_['home_goals'])} – {int(d_['away_goals'])} {d_['away']} · {r.stage_lbl}"
    return f"G{gn_} · {pd.Timestamp(r.date):%a %b %d} {r.local_time_ET} · {r.home} vs {r.away} · {r.stage_lbl}"


labels = {_glabel(r): (r.home, r.away, int(r.game_number)) for r in games}
for i, x in enumerate(C.NATIONS):
    for y in C.NATIONS[i + 1:]:
        labels[f"Hypothetical · {x} vs {y}"] = (x, y, None)
c1, c2 = st.columns([3, 1])
_first_open = next((i for i, (k_, v_) in enumerate(labels.items()) if not k_.startswith("✅")), 0)
pick = c1.selectbox("Game", list(labels), index=_first_open, label_visibility="collapsed")
h, a, gn = labels[pick]
row = next((r for r in games if gn is not None and int(r.game_number) == gn), None)
final = None
is_final = done is not None and gn is not None and gn in done.index
live = gn is not None and not is_final and C.PM.started(gn)
rec = C.prematch_record(gn) if (is_final or live) else None
if rec is not None and (rec["home"], rec["away"]) != (h, a):
    rec = None
if is_final:
    final = f"{done.loc[gn, 'home']} {int(done.loc[gn, 'home_goals'])} – {int(done.loc[gn, 'away_goals'])} {done.loc[gn, 'away']}"
if rec is not None:
    # started / completed game: the projection frozen at kick-off (exact inputs saved then, same simulation)
    sim, P_pre, T_pre = C.prematch_game(rec)
elif is_final:
    # no frozen record: rebuild the pre-match model (games played earlier only, current overrides and settings)
    sim = C.game_before(settings, h, a, gn)
    P_pre, T_pre, *_ = C.model_before(settings, gn)
else:
    sim = C.game(settings, h, a, gn)           # always simulated in the scheduled orientation (game overrides are by side)
    P_pre, T_pre = P, T
if c2.toggle("Swap sides", False):
    h, a = a, h
    sim = C.swap_sim(sim)
g = C.E.game_summary(sim)
sp, tl = C.E.main_lines(sim)
if final or live:
    _how = (f"frozen at kick-off ({rec['frozen_utc'][:16].replace('T', ' ')} UTC): default model settings + the overrides "
            f"saved then + games played earlier. Later edits do not change it."
            if rec is not None and rec.get("source") != "reconstructed" else
            "rebuilt from games played earlier (no kick-off freeze was saved for this game)"
            + (" with the overrides saved when it was first rebuilt." if rec is not None else
               " with your current overrides and settings."))
    _ttl = f"FINAL · {final}" if final else "IN PROGRESS"
    st.markdown(f"<div class='card glg-ok' style='margin-bottom:10px'>"
                f"<b class='t'>{_ttl}</b><br><span class='note'>Projections on this page are the "
                f"<b>pre-match</b> projection, {_how}</span></div>", unsafe_allow_html=True)
C.match_card(h, a, g, sp, tl, final)
st.write("")

_secs = (["Pre-match vs actual"] if final else []) + ["Game lines", "Player props", "Lineups", "Distributions"]
section = st.segmented_control("Section", _secs, default=_secs[0], key=f"gc_sec_{gn}_{bool(final)}",
                               label_visibility="collapsed") or _secs[0]
m_game, m_props, m_3way = disp["margins"]["game"], disp["margins"]["props"], disp["margins"]["game3"]
m_lean = disp["margins"]["prop_lean"]

if section == "Pre-match vs actual":
    ah, aa = int(done.loc[gn, "home_goals"]), int(done.loc[gn, "away_goals"])
    if done.loc[gn, "home"] != h:                      # sides swapped in the view
        ah, aa = aa, ah
    gh_, ga_ = sim["gh"], sim["ga"]
    mg, tt = gh_ - ga_, gh_ + ga_
    pct = lambda x, v: float((x < v).mean() + 0.5 * (x == v).mean())
    win_side = h if ah > aa else a
    p_win = float((gh_ > ga_).mean()) if ah > aa else float((ga_ > gh_).mean())
    st.markdown("##### Team")
    trows = [
        {"": f"{h} goals", "Pre-match proj": gh_.mean(), "80% range": f"{np.percentile(gh_, 10):.0f}–{np.percentile(gh_, 90):.0f}",
         "Actual": ah, "Diff": ah - gh_.mean(), "Percentile": pct(gh_, ah)},
        {"": f"{a} goals", "Pre-match proj": ga_.mean(), "80% range": f"{np.percentile(ga_, 10):.0f}–{np.percentile(ga_, 90):.0f}",
         "Actual": aa, "Diff": aa - ga_.mean(), "Percentile": pct(ga_, aa)},
        {"": "Total", "Pre-match proj": tt.mean(), "80% range": f"{np.percentile(tt, 10):.0f}–{np.percentile(tt, 90):.0f}",
         "Actual": ah + aa, "Diff": ah + aa - tt.mean(), "Percentile": pct(tt, ah + aa)},
        {"": f"Margin ({h})", "Pre-match proj": mg.mean(), "80% range": f"{np.percentile(mg, 10):+.0f} to {np.percentile(mg, 90):+.0f}",
         "Actual": ah - aa, "Diff": ah - aa - mg.mean(), "Percentile": pct(mg, ah - aa)}]
    k = st.columns(4)
    k[0].metric("Winner", win_side, f"pre-match win chance {p_win:.0%}", delta_color="off")
    k[1].metric("Pre-match spread", f"{C.ABBR.get(h, h)} {sp:+.1f}" if sp < 0 else f"{C.ABBR.get(a, a)} {-sp:+.1f}",
                "covered" if (ah - aa) + sp > 0 else "not covered", delta_color="off")
    k[2].metric("Pre-match total", f"{tl}", "OVER" if ah + aa > tl else "UNDER", delta_color="off")
    k[3].metric("Pre-match OT chance", f"{sim['ot'].mean():.0%}", "one-goal game" if abs(ah - aa) == 1 else None, delta_color="off")
    st.dataframe(pd.DataFrame(trows), hide_index=True, width="stretch",
                 column_config={"Pre-match proj": st.column_config.NumberColumn(format="%.1f"),
                                "Diff": st.column_config.NumberColumn("Actual − proj", format="%+.1f"),
                                "Percentile": st.column_config.ProgressColumn("Where actual fell in the sim", min_value=0, max_value=1,
                                                                              format="percent")})
    st.markdown("##### Players")
    _b = C.pbox()
    bx = _b[_b.game_number.astype(int) == gn] if _b is not None and len(_b) else None
    PI_ = P_pre.set_index("player_uid")
    prow = []
    for side in ("home", "away"):
        G, A = sim[f"{side}_goals"], sim[f"{side}_assists"]
        for j, u in enumerate(sim[f"{side}_uids"]):
            act = bx[bx.player_uid == u] if bx is not None else None
            ag = int(act.g.sum()) if act is not None and len(act) else None
            aa_ = int(act.a.sum()) if act is not None and len(act) else None
            pts = G[:, j] + A[:, j]
            prow.append({"Team": C.ABBR[sim[side]], "Player": PI_.player.get(u, u), "Proj G": G[:, j].mean(), "G": ag,
                         "Proj A": A[:, j].mean(), "A": aa_, "Proj Pts": pts.mean(),
                         "Pts": None if ag is None else ag + aa_,
                         "Pts diff": None if ag is None else ag + aa_ - pts.mean(),
                         "P(1+ G)": float((G[:, j] >= 1).mean()), "P(2+ G)": float((G[:, j] >= 2).mean()),
                         "P(3+ Pts)": float((pts >= 3).mean()),
                         "Hit": "" if ag is None else " ".join(x for x, ok in (("1+G", ag >= 1), ("2+G", ag >= 2), ("3+P", ag + aa_ >= 3)) if ok)})
    if bx is not None and len(bx):        # players with stats who were not projected to dress
        proj_u = set(sim["home_uids"]) | set(sim["away_uids"])
        Pall = P.set_index("player_uid")
        for u, x in bx.groupby("player_uid")[["g", "a"]].sum().iterrows():
            if u not in proj_u and Pall.pos.get(u) != "G":
                prow.append({"Team": C.ABBR.get(Pall.nation.get(u), ""), "Player": f"{Pall.player.get(u, u)} (not projected to dress)",
                             "Proj G": 0.0, "G": int(x.g), "Proj A": 0.0, "A": int(x.a), "Proj Pts": 0.0, "Pts": int(x.g + x.a),
                             "Pts diff": float(x.g + x.a), "P(1+ G)": 0.0, "P(2+ G)": 0.0, "P(3+ Pts)": 0.0, "Hit": ""})
    PR = pd.DataFrame(prow).sort_values(["Team", "Proj Pts"], ascending=[True, False])
    if bx is not None and len(bx):
        PR.loc[PR.G.isna(), "Hit"] = "did not play"
    PR = PR.astype({c_: "Float64" for c_ in ("G", "A", "Pts", "Pts diff")})
    st.dataframe(PR, hide_index=True, width="stretch", height=min(42 + 35 * len(PR), 860),
                 column_config={**{c_: st.column_config.NumberColumn(format="%.2f") for c_ in ("Proj G", "Proj A", "Proj Pts")},
                                **{c_: st.column_config.NumberColumn(format="%d") for c_ in ("G", "A", "Pts")},
                                "Pts diff": st.column_config.NumberColumn("Pts − proj", format="%+.2f"),
                                **{c_: st.column_config.NumberColumn(format="percent") for c_ in ("P(1+ G)", "P(2+ G)", "P(3+ Pts)")},
                                "Hit": st.column_config.TextColumn("Hit (actual)")})
    if bx is None or not len(bx):
        st.info("Player box score for this game is not loaded yet; actual player stats appear here once the 'GLG results "
                "update' Action has pulled it from the PLL stats API.")
    else:
        hp = PR[PR.G.notna() & ~PR.Player.str.contains("not projected")]
        st.caption(f"Players: goals MAE {(hp.G - hp['Proj G']).abs().mean():.2f}, assists MAE {(hp.A - hp['Proj A']).abs().mean():.2f}, "
                   f"points MAE {(hp.Pts - hp['Proj Pts']).abs().mean():.2f}. Pre-match 2+ goal chances summed to "
                   f"{hp['P(2+ G)'].sum():.1f} expected hits; actual {int((hp.G >= 2).sum())}.")
    # goalies
    if bx is not None and "saves" in bx and bx.saves.notna().any():
        gk = bx[bx.player_uid.map(P.set_index("player_uid").pos) == "G"]
        if len(gk):
            st.markdown("##### Goalies (actual)")
            st.dataframe(pd.DataFrame({"Team": gk.player_uid.map(P.set_index("player_uid").nation).map(C.ABBR),
                                       "Goalie": gk.player_uid.map(P.set_index("player_uid").player),
                                       "Saves": gk.saves, "GA": gk.goals_against}), hide_index=True, width="stretch")

elif section == "Game lines":
    if disp["view"] == "Prices":
        gh, ga = sim["gh"], sim["ga"]
        marg, tot = gh - ga, gh + ga
        ch, ca = C.COLOR.get(h), C.COLOR.get(a)
        ph = float((gh > ga).mean())
        # ---- headline markets
        c1, c2, c3 = st.columns(3)
        with c1:
            C.market_card("Moneyline", [C.tile_html(h, ph, disp, m_game, color=ch), C.tile_html(a, 1 - ph, disp, m_game, color=ca)])
        with c2:
            pc = float((marg + sp > 0).mean())
            fav_, dog_ = (h, a) if sp < 0 else (a, h)
            C.market_card(f"Spread · main {fav_} {-abs(sp):+.1f}",
                          [C.tile_html(f"{h} {sp:+.1f}", pc, disp, m_game, color=ch),
                           C.tile_html(f"{a} {-sp:+.1f}", 1 - pc, disp, m_game, color=ca)])
        with c3:
            po = float((tot > tl).mean())
            C.market_card(f"Total · main {tl}", [C.tile_html(f"Over {tl}", po, disp, m_game), C.tile_html(f"Under {tl}", 1 - po, disp, m_game)])
        st.write("")
        # ---- alternate lines with ladder charts
        a1, a2 = st.columns(2)
        with a1:
            lines_sp = [v for v in (x + 0.5 for x in range(int(np.floor(sp)) - 7, int(np.floor(sp)) + 8)) if abs(v) >= C.E.MIN_SPREAD]
            lab_sp = [f"{v:+.1f}" for v in lines_sp]
            Ls = float(st.select_slider(f"Alternate spread ({h})", options=lab_sp, value=f"{sp:+.1f}" if f"{sp:+.1f}" in lab_sp else lab_sp[len(lab_sp) // 2]))
            pc = float((marg + Ls > 0).mean())
            C.market_card(f"Spread {h} {Ls:+.1f}", [C.tile_html(f"{h} {Ls:+.1f}", pc, disp, m_game, color=ch),
                                                     C.tile_html(f"{a} {-Ls:+.1f}", 1 - pc, disp, m_game, color=ca)])
            lad = go.Figure(go.Scatter(x=lines_sp, y=[(marg + L_ > 0).mean() for L_ in lines_sp], mode="lines+markers", line=dict(color=ch)))
            lad.add_vline(x=Ls, line_dash="dot", line_color="rgba(148,163,184,.8)")
            C.fig_layout(lad, 230, None, yaxis_tickformat=".0%", xaxis_title=f"{h} spread", yaxis_title="cover %")
            st.plotly_chart(lad, width="stretch", key="lad_sp")
        with a2:
            lines_t = [x + 0.5 for x in range(int(np.floor(tl)) - 7, int(np.floor(tl)) + 7)]
            Lt = st.select_slider("Alternate total", options=lines_t, value=tl if tl in lines_t else lines_t[7])
            po = float((tot > Lt).mean())
            C.market_card(f"Total {Lt}", [C.tile_html(f"Over {Lt}", po, disp, m_game), C.tile_html(f"Under {Lt}", 1 - po, disp, m_game)])
            lad = go.Figure(go.Scatter(x=lines_t, y=[(tot > L_).mean() for L_ in lines_t], mode="lines+markers", line=dict(color="#3B7BFF")))
            lad.add_vline(x=Lt, line_dash="dot", line_color="rgba(148,163,184,.8)")
            C.fig_layout(lad, 230, None, yaxis_tickformat=".0%", xaxis_title="total line", yaxis_title="over %")
            st.plotly_chart(lad, width="stretch", key="lad_tot")
        # ---- team totals + regulation 3-way
        b1, b2, b3 = st.columns([1, 1, 1.4])
        for col, g_, nm, cl in ((b1, gh, h, ch), (b2, ga, a, ca)):
            with col:
                med = float(np.round(np.median(g_))) + 0.5
                L_ = st.select_slider(f"{nm} team total", options=[med + d for d in range(-4, 5)], value=med, key=f"tt_{nm}_{gn}")
                pov = float((g_ > L_).mean())
                C.market_card(f"{nm} team total {L_}", [C.tile_html(f"Over {L_}", pov, disp, m_game, color=cl),
                                                         C.tile_html(f"Under {L_}", 1 - pov, disp, m_game, color=cl)])
        with b3:
            rh, ra = sim["reg_h"], sim["reg_a"]
            probs = [float((rh > ra).mean()), float((rh == ra).mean()), float((ra > rh).mean())]
            book = C.E.power_margin(probs, m_3way)
            st.write("")
            st.write("")
            C.market_card("Regulation result (3-way)", [C.tile_html(h, probs[0], disp, m_3way, book[0], ch),
                                                         C.tile_html("Tie → OT", probs[1], disp, m_3way, book[1]),
                                                         C.tile_html(a, probs[2], disp, m_3way, book[2], ca)], cols=3)
        with st.expander("All game markets as a table"):
            st.dataframe(C.style_prices(C.game_markets(sim, disp, m_game, m_3way)), hide_index=True, width="stretch", height=520)
        st.caption(f"Fair = 1 / true probability. Book = two-way markets on {C.margin_label(m_game)}, 3-way at {m_3way:.1%} (power method). The bar under each price is "
                   "the true probability. Odds format and fair / book display are in the sidebar.")
    else:
        m, tot = sim["gh"] - sim["ga"], sim["gh"] + sim["ga"]
        proj = pd.DataFrame([
            {"Metric": f"{h} win probability", "Value": f"{g['p_home']:.1%}"},
            {"Metric": f"{a} win probability", "Value": f"{g['p_away']:.1%}"},
            {"Metric": "Projected score", "Value": f"{g['exp_home']:.2f} – {g['exp_away']:.2f}"},
            {"Metric": "Expected margin (mean / median)", "Value": f"{g['exp_margin']:+.2f} / {g['median_margin']:+.0f}"},
            {"Metric": "Expected total", "Value": f"{g['exp_total']:.2f}"},
            {"Metric": f"P({h} by 3+)", "Value": f"{(m >= 3).mean():.1%}"},
            {"Metric": f"P({a} by 3+)", "Value": f"{(m <= -3).mean():.1%}"},
            {"Metric": "P(one-goal game)", "Value": f"{(np.abs(m) == 1).mean():.1%}"},
            {"Metric": "P(overtime)", "Value": f"{g['p_ot']:.1%}"},
            {"Metric": "Team strengths (log)", "Value": f"{h} {T_pre.loc[h, 'strength']:+.2f} · {a} {T_pre.loc[a, 'strength']:+.2f}"}])
        cc = st.columns([1, 1])
        cc[0].dataframe(proj, hide_index=True, width="stretch", height=390)
        sc = pd.crosstab(np.clip(sim["gh"], 5, 30), np.clip(sim["ga"], 5, 30), normalize=True)
        fig = go.Figure(go.Heatmap(z=sc.values, x=sc.columns, y=sc.index, colorscale=[[0, "rgba(59,123,255,0)"], [0.15, "rgba(59,123,255,.25)"], [1, "#1D4ED8" if not C.is_dark() else "#7AA7FF"]],
                                   hovertemplate=h + " %{y} – " + a + " %{x}: %{z:.2%}<extra></extra>"))
        C.fig_layout(fig, 400, "Final score probability", xaxis_title=a, yaxis_title=h)
        cc[1].plotly_chart(fig, width="stretch")

elif section == "Player props":
    LINES = {"Goals": [0.5, 1.5, 2.5, 3.5, 4.5], "Assists": [0.5, 1.5, 2.5, 3.5], "Points": [0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5]}

    def _parse_price(txt, mode):
        """Typed price -> probability in the chosen odds format (American -150 / +200, decimal 2.50, or % 60)."""
        t = str(txt).strip().replace("%", "")
        if not t:
            return None
        v = float(t)
        if mode == "American":
            if -100 < v < 100:
                raise ValueError("American odds are -100 or lower, or +100 or higher")
            return C.E.american_to_prob(v)
        if mode == "Decimal":
            if v <= 1:
                raise ValueError("decimal odds must be above 1.00")
            return 1 / v
        return v / 100 if v > 1 else v

    def reprice_panel(who, nat, G_, A_):
        """Quote one over (fair or book) for this player; every other line is repriced from the same shift."""
        st.markdown("---")
        st.markdown(f"##### 🔁 Reprice {who} from one line")
        st.caption("Set the price of one over and every goals / assists / points line for this player follows. The model's "
                   "simulated draws for him are re-weighted (an exponential tilt) until that over hits your price, so his "
                   "distribution keeps its shape and goals, assists and points stay consistent with each other. "
                   "Book prices use the same margin and over lean as the board. Nothing is saved.")
        mode = disp["odds"]
        c1, c2, c3, c4 = st.columns([1.1, 0.9, 1.1, 1.2])
        mk = c1.selectbox("Market", list(LINES), index=2, key=f"rp_mk_{who}")
        ln = c2.selectbox("Over", LINES[mk], index=min(2, len(LINES[mk]) - 1), key=f"rp_ln_{who}_{mk}")
        kind = c3.segmented_control("Price is", ["Book", "Fair"], default="Book", key=f"rp_kind_{who}") or "Book"
        X0 = {"Goals": G_, "Assists": A_, "Points": G_ + A_}[mk]
        cur_true = float((X0 > ln).mean())
        cur_book = float(C.E.margined([C.E.lean_over_prob(X0, ln, m_lean)], m_props)[0])
        cur = C.fmt_odds(cur_book if kind == "Book" else cur_true, mode)
        txt = c4.text_input(f"Your {kind.lower()} price ({mode})", value="", placeholder=f"now {cur}", key=f"rp_px_{who}_{mk}_{ln}_{kind}")
        try:
            q = _parse_price(txt, mode)
        except ValueError as e:
            st.error(f"Could not read that price: {e}")
            return
        if q is None:
            st.caption(f"Model now: {mk} over {ln} — fair {C.fmt_odds(cur_true, mode)}, book {C.fmt_odds(cur_book, mode)}. "
                       "Type a price to reprice the ladder.")
            return
        if not 0 < q < 1:
            st.error("The price must be a probability between 0 and 100%.")
            return
        if kind == "Book":
            th, p_new = C.E.book_to_true_over(q, X0, ln, m_props, m_lean)
        else:
            th, p_new = C.E.solve_tilt(X0, ln, q)
        w = C.E.tilt_weights(X0, th)
        hit = C.E.margined([C.E.lean_over_prob(X0, ln, m_lean, w)], m_props)[0] if kind == "Book" else p_new
        if abs(hit - q) > 0.005:
            st.warning(f"That price is outside what this player's simulation can reach; the closest is "
                       f"{C.fmt_odds(hit, mode)} and the ladder below uses it.")
        Gm, Am = float((w * G_).sum()), float((w * A_).sum())
        k = st.columns(3)
        k[0].metric("Goals", f"{Gm:.2f}", f"{Gm - G_.mean():+.2f}")
        k[1].metric("Assists", f"{Am:.2f}", f"{Am - A_.mean():+.2f}")
        k[2].metric("Points", f"{Gm + Am:.2f}", f"{Gm + Am - (G_ + A_).mean():+.2f}")
        rows_ = []
        for mk2, L2 in LINES.items():
            X = {"Goals": G_, "Assists": A_, "Points": G_ + A_}[mk2]
            for L in L2:
                p0 = float((X > L).mean()); p1 = float(w[X > L].sum())
                b0 = float(C.E.margined([C.E.lean_over_prob(X, L, m_lean)], m_props)[0])
                b1 = float(C.E.margined([C.E.lean_over_prob(X, L, m_lean, w)], m_props)[0])
                if max(p0, p1) < 0.002:
                    continue
                rows_.append({"Market": mk2, "Over": L, "Model true": p0, "New true": p1,
                              "Model fair": C.fmt_odds(p0, mode), "New fair": C.fmt_odds(p1, mode),
                              "Model book": C.fmt_odds(b0, mode), "New book": C.fmt_odds(b1, mode),
                              "Quoted": "◀" if (mk2 == mk and L == ln) else ""})
        R = pd.DataFrame(rows_)
        st.dataframe(R, hide_index=True, width="stretch", height=min(42 + 35 * len(R), 640),
                     column_config={"Over": st.column_config.NumberColumn(format="%.1f"),
                                    "Model true": st.column_config.NumberColumn(format="percent"),
                                    "New true": st.column_config.ProgressColumn(min_value=0, max_value=1, format="percent"),
                                    "Quoted": st.column_config.TextColumn("", width="small")})
        st.download_button("⬇️ Download repriced ladder (CSV)", R.to_csv(index=False), file_name=f"reprice_{who.replace(' ', '_')}.csv",
                           key=f"rp_dl_{who}")

    PI = P_pre.set_index("player_uid")
    f1, f2, f3, f4 = st.columns([1.1, 1.3, 1.6, 1.1])
    stat = f1.segmented_control("Market", ["Goals", "Assists", "Points"], default="Points") or "Points"
    team = f2.segmented_control("Team", ["Both", C.ABBR[h], C.ABBR[a]], default="Both") or "Both"
    line_opts = {"Goals": [0.5, 1.5, 2.5, 3.5, 4.5], "Assists": [0.5, 1.5, 2.5, 3.5],
                 "Points": [0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5]}[stat]
    L = f3.select_slider("Line", options=line_opts, value={"Goals": 1.5, "Assists": 0.5, "Points": 2.5}[stat])
    sort = f4.selectbox("Sort", ["Projection", "Over %", "Player"])
    rows, dists = [], {}
    for side in ("home", "away"):
        if team != "Both" and C.ABBR[sim[side]] != team:
            continue
        G, A = sim[f"{side}_goals"], sim[f"{side}_assists"]
        for j, u in enumerate(sim[f"{side}_uids"]):
            x = {"Goals": G[:, j], "Assists": A[:, j], "Points": G[:, j] + A[:, j]}[stat]
            po, fo, fu = C.prop_fields(x, L, disp, m_props, m_lean)
            r = {"Team": C.ABBR[sim[side]], "Player": PI.loc[u, "player"], "Role": PI.loc[u, "pos"], "Proj": float(x.mean()), "Over %": po}
            if disp["view"] == "Prices":
                for side_, f_ in (("Over", fo), ("Under", fu)):
                    for k_, lbl_ in (("Fair", "fair"), ("Book", "book")):
                        if k_ in f_:
                            r[f"{side_} {lbl_}"] = f_[k_]
            rows.append(r)
            dists[PI.loc[u, "player"]] = (sim[side], G[:, j], A[:, j])
    df = pd.DataFrame(rows)
    df = df.sort_values({"Projection": "Proj", "Over %": "Over %", "Player": "Player"}[sort], ascending=(sort == "Player"))
    left, right = st.columns([1.55, 1])
    with left:
        st.markdown(f"**{stat} — over {L}**")
        st.dataframe(df, hide_index=True, width="stretch", height=min(42 + 35 * len(df), 760),
                     column_config={"Proj": st.column_config.NumberColumn(f"Proj {stat.lower()}", format="%.2f"),
                                    "Over %": st.column_config.ProgressColumn(f"P(over {L})", min_value=0, max_value=1, format="percent")})
    with right:
        who = st.selectbox("Player detail", list(df.Player))
        nat, G_, A_ = dists[who]
        X = {"Goals": G_, "Assists": A_, "Points": G_ + A_}[stat]
        xs = np.arange(0, max(int(np.percentile(X, 99.5)), 3) + 1)
        fig = go.Figure(go.Bar(x=xs, y=[(X == v).mean() for v in xs],
                               marker_color=[C.COLOR.get(nat) if v > L else C.muted() for v in xs]))
        C.fig_layout(fig, 260, f"{who}: {stat.lower()} distribution (over {L} in colour)", yaxis_tickformat=".0%")
        st.plotly_chart(fig, width="stretch", key="pdist")
        lad = []
        for Lx in line_opts:
            po, fo, fu = C.prop_fields(X, Lx, disp, m_props, m_lean)
            r = {"Line": Lx, "Over %": po}
            if disp["view"] == "Prices":
                for side_, f_ in (("Over", fo), ("Under", fu)):
                    for k_, lbl_ in (("Fair", "fair"), ("Book", "book")):
                        if k_ in f_:
                            r[f"{side_} {lbl_}"] = f_[k_]
            lad.append(r)
        st.dataframe(pd.DataFrame(lad), hide_index=True, width="stretch",
                     column_config={"Over %": st.column_config.ProgressColumn("P(over)", min_value=0, max_value=1, format="percent")})
        st.caption(f"Expected: {G_.mean():.2f} G · {A_.mean():.2f} A · {(G_ + A_).mean():.2f} pts")
    reprice_panel(who, nat, G_, A_)
    st.caption("Points = goals + assists (no 2-pointers). Only dressed players are listed (12-man game roster). "
               + (f"Book prices: {C.margin_label(m_props)} (each side priced as its own bet), long-odds rungs leaned up to +{m_lean:.0%} (none at 50%+ true chance)." if disp["view"] == "Prices" else
                  "Switch the sidebar to Prices for fair / book odds in the board."))
    from glg import boss_export as BX
    _bmeta = {"game_number": gn, "game_date": str(row.date)[:10] if row is not None else ""}
    st.download_button("⬇️ Download BOSS file (all player props, this game)", data=BX.export_json(sim, P_pre, m_props, _bmeta, lean=m_lean),
                       file_name=BX.suggest_filename(sim, _bmeta), mime="application/json",
                       help="Goals / assists / points X+ ladders with true and margined one-way prices, in the PLL BOSS Tool "
                            "import format. Upload it in the BOSS Tool to build the X+ markets.")

elif section == "Lineups":
    st.markdown("**Game-day lineups** — 12 dressed per game (10 field + 2 G); set the actual scratches once the list is out.")
    with st.expander("Lineup rules"):
        st.caption("World Lacrosse Rule 3.1.1 allows 12 players per game (incl. goalkeepers); the eligible list is due 20 minutes "
                   "before the game (Rule 3.1.2). GLG rosters have 13, so one player sits. Default: 10 field + 2 goalies dressed "
                   "(the USA/Canada Pan-Am pattern), with the lowest field player on the Depth Chart sitting (a player who sat "
                   "his team's last game ranks below those who played).")
    if gn is None:
        st.info("Lineups can be set for scheduled games only (hypothetical matchups use the depth-chart default).")
    else:
        ov = C.E.load_overrides()
        lo = ov.get("lineups", {}).get(str(gn), {})
        cols = st.columns(2)
        new = {}
        for col, nat in zip(cols, (row.home, row.away)):
            q_ = P[(P.nation == nat) & P.active & (P.pos != "G")].sort_values("depth_rank")
            names = dict(zip(q_.player, q_.player_uid))
            default_out = [n for n, u in names.items() if u in C.E.scratched(P, nat, C.E.Settings(**settings), gn)]
            pick_ = col.multiselect(f"{nat}: field players NOT dressed", list(names), default_out, key=f"lu_{gn}_{nat}")
            if nat in lo or set(names[n] for n in pick_) != set(names[n] for n in default_out):
                new[nat] = [names[n] for n in pick_]      # store only a nation whose scratches differ from the default
            col.caption(f"{len(q_) - len(pick_)} field players dressed" + (" · custom lineup saved" if nat in lo else " · depth-chart default"))
        b1, b2, _ = st.columns([1, 1, 3])
        if b1.button("💾 Save lineups for this game", type="primary"):
            if new:
                ov.setdefault("lineups", {})[str(gn)] = new
            else:
                ov.get("lineups", {}).pop(str(gn), None)
            C.E.save_overrides(ov); st.cache_data.clear(); st.rerun()
        if b2.button("Use depth-chart default"):
            ov.get("lineups", {}).pop(str(gn), None)
            C.E.save_overrides(ov); st.cache_data.clear(); st.rerun()
        st.caption("Scratched players get no props for this game; their share of team goals goes to the dressed players.")

else:
    m, tot = sim["gh"] - sim["ga"], sim["gh"] + sim["ga"]
    cc = st.columns(2)
    xs = np.arange(m.min(), m.max() + 1)
    f1 = go.Figure(go.Bar(x=xs, y=[(m == x).mean() for x in xs], marker_color=[C.COLOR[h] if x > 0 else C.COLOR[a] for x in xs]))
    C.fig_layout(f1, 340, f"Margin ({h} − {a})", yaxis_tickformat=".0%")
    xt = np.arange(tot.min(), tot.max() + 1)
    f2 = go.Figure(go.Bar(x=xt, y=[(tot == x).mean() for x in xt], marker_color="#3B7BFF"))
    f2.add_vline(x=tl, line_dash="dash", line_color=C.ink(), annotation_text=f"main {tl}")
    C.fig_layout(f2, 340, "Total goals", yaxis_tickformat=".0%")
    cc[0].plotly_chart(f1, width="stretch")
    cc[1].plotly_chart(f2, width="stretch")

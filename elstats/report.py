"""Round report: a short Markdown write-up with charts after each gameday.

    python -m elstats report                 # latest complete round of the newest season on disk
    python -m elstats report --round 14      # a specific regular-season round

`python -m elstats refresh` also writes the report for the latest complete round.
Output goes to ``reports/<season>/round-<n>/`` (``README.md`` plus PNG charts), so it
renders on GitHub and in any Markdown viewer.

Sections: the round's results, standout players (best games, biggest jumps over their own
average), team form (standings movement, season vs last-5 net rating) and the same point in
past seasons (league profile, what past teams with the same record went on to do, leaders).
Everything is read from the processed tables, so the report needs no network.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import pipeline as P
from .advanced import FT_WEIGHT, player_totals

log = logging.getLogger("elstats")

REPORTS_DIR = Path(os.environ.get("ELSTATS_REPORTS_DIR", "reports"))

MIN_MINUTES = 10        # a "game" for round leaderboards
SCATTER_MINUTES = 15    # players shown in the usage / efficiency chart
PRIOR_GAMES = 5         # games needed before a player's own average counts
DIRECT_PLAYOFF, PLAY_IN = 6, 10

# Short display names; anything missing falls back to the official name.
SHORT = {
    "ASV": "ASVEL", "BAR": "Barcelona", "BAS": "Baskonia", "BER": "ALBA Berlin", "BES": "Besiktas",
    "DUB": "Dubai", "HTA": "Hapoel Tel Aviv", "IST": "Anadolu Efes", "MAD": "Real Madrid",
    "MCO": "Monaco", "MIL": "Milan", "MUN": "Bayern", "OLY": "Olympiacos", "PAM": "Valencia",
    "PAN": "Panathinaikos", "PAR": "Partizan", "PRS": "Paris", "RED": "Crvena Zvezda",
    "TEL": "Maccabi Tel Aviv", "ULK": "Fenerbahce", "VIR": "Virtus Bologna", "ZAL": "Zalgiris",
}

# Colours (light surface): one highlight hue, gray for context, blue/red for up/down.
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
HIGHLIGHT, CONTEXT = "#257de0", "#b3b3b3"
UP, DOWN = "#257de0", "#ec4647"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def season_label(season: str) -> str:
    y = int(season[1:])
    return f"{y}-{str(y + 1)[-2:]}"


SUFFIXES = {"II", "III", "IV", "V", "JR", "SR"}


def player_label(name: str) -> str:
    """'MOTLEY, JOHNATHAN' -> 'Johnathan Motley'."""
    if not isinstance(name, str):
        return ""
    last, _, first = name.partition(",")
    words = f"{first.strip()} {last.strip()}".split()
    return " ".join((w.title() if w.upper().startswith(("JR", "SR")) else w.upper())
                    if w.upper().rstrip(".") in SUFFIXES else w.title() for w in words)


def team_label(code: str, names: dict[str, str] | None = None) -> str:
    return SHORT.get(code) or (names or {}).get(code, code)


def pct(x, digits=1) -> str:
    return "–" if pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=1, sign=False) -> str:
    if pd.isna(x):
        return "–"
    return f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"


def md_table(df: pd.DataFrame, align: str | None = None) -> str:
    """Render a small DataFrame of strings as a Markdown table. align: 'l'/'r' per column."""
    cols = list(df.columns)
    align = align or "l" + "r" * (len(cols) - 1)
    head = "| " + " | ".join(cols) + " |"
    sep = "|" + "|".join(":---" if a == "l" else "---:" for a in align) + "|"
    rows = ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, sep, *rows])


def available_seasons() -> list[str]:
    base = P.DATA_DIR / "processed"
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and (p / "games.parquet").exists())


def latest_complete_round(season: str, phase: str = "RS") -> int | None:
    g = P.load("games", season)
    g = g[g["phase"] == phase]
    if g.empty:
        return None
    by = g.groupby("round")["played"].agg(["sum", "size"])
    done = by[by["sum"] == by["size"]]
    return int(done.index.max()) if not done.empty else None


def league_profile(team_box: pd.DataFrame, team_adv: pd.DataFrame) -> dict[str, float]:
    """League-wide pace, ORtg, 3PA rate and eFG% from summed totals."""
    poss = team_adv["poss"].sum()
    fga = (team_box["fg2a"] + team_box["fg3a"]).sum()
    fgm = (team_box["fg2m"] + team_box["fg3m"]).sum()
    return {
        "pace": poss * 40 / (team_adv["minutes"].sum() / 5),
        "ortg": 100 * team_adv["pts"].sum() / poss,
        "fg3a_rate": team_box["fg3a"].sum() / fga,
        "efg_pct": (fgm + 0.5 * team_box["fg3m"].sum()) / fga,
    }


# --------------------------------------------------------------------------
# data for one report
# --------------------------------------------------------------------------
@dataclass
class RoundData:
    season: str
    phase: str
    rnd: int
    games: pd.DataFrame          # the round's games
    all_games: pd.DataFrame      # the whole season schedule
    pa: pd.DataFrame             # player_advanced, whole season
    ta: pd.DataFrame             # team_advanced, whole season
    tb: pd.DataFrame             # team_boxscores, whole season
    form: pd.DataFrame           # team_form, whole season
    standings: pd.DataFrame      # whole season
    names: dict[str, str]
    past: list[str]              # earlier seasons on disk


def load_round(season: str, rnd: int, phase: str = "RS") -> RoundData:
    games = P.load("games", season)
    rg = games[(games["phase"] == phase) & (games["round"] == rnd)].sort_values("utc_date")
    if rg.empty:
        raise ValueError(f"{season} has no {phase} round {rnd}")
    if not rg["played"].all():
        log.warning("%s %s round %s is not complete (%d/%d played)", season, phase, rnd,
                    int(rg["played"].sum()), len(rg))
    names = dict(zip(games["home_code"], games["home_name"])) | dict(zip(games["away_code"], games["away_name"]))
    return RoundData(
        season=season, phase=phase, rnd=rnd, games=rg[rg["played"]], all_games=games,
        pa=P.load("player_advanced", season), ta=P.load("team_advanced", season),
        tb=P.load("team_boxscores", season), form=P.load("team_form", season),
        standings=P.load("standings", season), names=names,
        past=[s for s in available_seasons() if s < season],
    )


# --------------------------------------------------------------------------
# sections
# --------------------------------------------------------------------------
def section_results(d: RoundData) -> tuple[str, dict]:
    g = d.games.copy()
    ta = d.ta[(d.ta["phase"] == d.phase) & (d.ta["round"] == d.rnd)]
    pace = ta.groupby("game_code")["pace"].first()
    pa = d.pa[(d.pa["phase"] == d.phase) & (d.pa["round"] == d.rnd) & (d.pa["minutes"] > 0)]
    top = pa.sort_values("pir", ascending=False).groupby("game_code").head(1).set_index("game_code")

    rows = []
    for r in g.itertuples():
        hs, as_ = int(r.home_score), int(r.away_score)
        home, away = team_label(r.home_code, d.names), team_label(r.away_code, d.names)
        score = f"{hs}-{as_}" + (f" ({r.ot_periods}OT)" if r.ot_periods else "")
        if hs > as_:
            home = f"**{home}**"
        else:
            away = f"**{away}**"
        t = top.loc[r.game_code] if r.game_code in top.index else None
        best = f"{player_label(t.player_name)} ({t.team_code}) {int(t.pir)}" if t is not None else "–"
        rows.append([home, score, away, abs(hs - as_), num(pace.get(r.game_code), 1), best])
    table = md_table(pd.DataFrame(rows, columns=["Home", "Score", "Away", "Margin", "Pace", "Top PIR"]),
                     "lrlrrl")

    margins = (g["home_score"] - g["away_score"]).abs()
    home_w = int((g["home_score"] > g["away_score"]).sum())
    season_ta = d.ta[d.ta["phase"] == d.phase]
    season_pace = (season_ta["poss"].sum() * 40) / (season_ta["minutes"].sum() / 5)
    round_pace = (ta["poss"].sum() * 40) / (ta["minutes"].sum() / 5)
    closest = g.loc[margins.idxmin()]
    biggest = g.loc[margins.idxmax()]
    facts = {"home_w": home_w, "n": len(g)}

    def game_txt(r):
        w, l = (r.home_code, r.away_code) if r.home_score > r.away_score else (r.away_code, r.home_code)
        ws, ls = max(r.home_score, r.away_score), min(r.home_score, r.away_score)
        return f"{team_label(w, d.names)} {int(ws)}-{int(ls)} {team_label(l, d.names)}"

    ot = int((g["ot_periods"] > 0).sum())
    bullets = [
        f"Home teams went **{home_w}-{len(g) - home_w}**; average margin **{margins.mean():.1f}** points"
        + (f"; {ot} game(s) went to overtime." if ot else "."),
        f"Closest: {game_txt(closest)}. Most lopsided: {game_txt(biggest)}.",
        f"Pace this round **{round_pace:.1f}** possessions per 40 minutes (season: {season_pace:.1f}).",
    ]
    return "## Results\n\n" + table + "\n\n" + "\n".join(f"- {b}" for b in bullets) + "\n", facts


def section_players(d: RoundData, out: Path) -> str:
    pa = d.pa[d.pa["phase"] == d.phase]
    rnd = pa[(pa["round"] == d.rnd) & (pa["minutes"] >= MIN_MINUTES)].copy()
    won = d.ta.set_index(["game_code", "team_code"])["won"]
    rnd["won"] = [bool(won.get((g, t), False)) for g, t in zip(rnd["game_code"], rnd["team_code"])]

    # each player's average before this round
    prior = pa[(pa["round"] < d.rnd) & (pa["minutes"] > 0)]
    pavg = prior.groupby("player_id").agg(prior_games=("game_code", "nunique"), prior_pir=("pir", "mean"),
                                          prior_pts=("pts", "mean"))
    rnd = rnd.join(pavg, on="player_id")
    rnd["pir_vs_avg"] = np.where(rnd["prior_games"] >= PRIOR_GAMES, rnd["pir"] - rnd["prior_pir"], np.nan)

    best = rnd.sort_values(["pir", "pts"], ascending=False).head(10)
    rows = []
    for r in best.itertuples():
        rows.append([player_label(r.player_name), team_label(r.team_code, d.names),
                     ("W" if r.won else "L") + f" vs {r.opp_code}", f"{r.minutes:.0f}", int(r.pts),
                     int(r.reb), int(r.ast), f"**{int(r.pir)}**", pct(r.ts_pct, 0), num(r.usg_pct, 0),
                     num(r.pir_vs_avg, 1, sign=True)])
    top_table = md_table(pd.DataFrame(rows, columns=[
        "Player", "Team", "Game", "MIN", "PTS", "REB", "AST", "PIR", "TS%", "USG%", "PIR vs avg"]),
        "lll" + "r" * 8)

    jumps = rnd.dropna(subset=["pir_vs_avg"]).sort_values("pir_vs_avg", ascending=False).head(5)
    jump_lines = [f"{player_label(r.player_name)} ({team_label(r.team_code, d.names)}): {int(r.pir)} PIR, "
                  f"{int(r.pts)} pts, against an average of {r.prior_pir:.1f} PIR / {r.prior_pts:.1f} pts"
                  for r in jumps.itertuples()]
    dips = rnd.dropna(subset=["pir_vs_avg"])
    dips = dips[dips["prior_pir"] >= 12].sort_values("pir_vs_avg").head(3)
    dip_lines = [f"{player_label(r.player_name)} ({team_label(r.team_code, d.names)}): {int(r.pir)} PIR "
                 f"in {r.minutes:.0f} min, usually {r.prior_pir:.1f}" for r in dips.itertuples()]

    # historical context for the round's best game
    allpa = P.load("player_advanced")
    allpa = allpa[allpa["minutes"] > 0]
    top = best.iloc[0]
    share = (allpa["pir"] >= top["pir"]).mean()
    since = season_label(min(allpa["season"]))
    context = (f"{player_label(top.player_name)}'s {int(top.pir)} PIR was the round's best; "
               f"only {100 * share:.1f}% of individual games since {since} reached that.")

    chart = chart_usage_efficiency(d, rnd, best.head(8)["player_id"].tolist(), out / "players.png")
    return "\n".join([
        "## Standout players\n",
        f"Best games of the round by PIR (minimum {MIN_MINUTES} minutes). *PIR vs avg* compares with the "
        f"player's own average before this round (shown once they have {PRIOR_GAMES}+ games).\n",
        top_table, "", context, "",
        *(["**Biggest jumps over their own average**\n", *[f"- {x}" for x in jump_lines], ""]
          if jump_lines else []),
        *(["**Quiet rounds from regular producers** (12+ PIR average)\n", *[f"- {x}" for x in dip_lines], ""]
          if dip_lines else []),
        f"![Usage vs true shooting]({chart.name})", "",
    ])


def section_form(d: RoundData, out: Path) -> str:
    st = d.standings
    cur = st[st["round"] == d.rnd].sort_values("position")
    if cur.empty:
        return ""
    prev = st[st["round"] == d.rnd - 1].set_index("team_code")["position"]

    # each team's form row as of its last game in or before this round
    f = d.form[(d.form["phase"] == d.phase) & (d.form["round"] <= d.rnd)].sort_values("utc_date")
    f = f.groupby("team_code").tail(1).set_index("team_code")

    rows = []
    for r in cur.itertuples():
        move = prev.get(r.team_code)
        if move is None or pd.isna(move):
            mv = ""
        else:
            delta = int(move) - int(r.position)
            mv = f"▲{delta}" if delta > 0 else (f"▼{-delta}" if delta < 0 else "–")
        fr = f.loc[r.team_code] if r.team_code in f.index else None
        n_std = fr["net_rtg_std"] if fr is not None else np.nan
        n_l5 = fr["net_rtg_last5"] if fr is not None else np.nan
        rows.append([int(r.position), team_label(r.team_code, d.names), f"{int(r.wins)}-{int(r.losses)}", mv,
                     " ".join(r.last5_form) if isinstance(r.last5_form, str) else "",
                     num(r.point_diff, 0, sign=True), num(n_std, 1, sign=True), num(n_l5, 1, sign=True),
                     num(n_l5 - n_std, 1, sign=True)])
    table = md_table(pd.DataFrame(rows, columns=[
        "#", "Team", "W-L", "Move", "Last 5", "Pt diff", "Net rtg (season)", "Net rtg (last 5)", "Trend"]),
        "rlrlrrrrr")

    fr = f.assign(trend=f["net_rtg_last5"] - f["net_rtg_std"])
    hot = fr.sort_values("trend", ascending=False).head(3)
    cold = fr.sort_values("trend").head(3)

    def lst(x):
        return ", ".join(f"{team_label(c, d.names)} ({t:+.1f})" for c, t in zip(x.index, x["trend"]))

    chart = chart_form(d, f, out / "form.png")
    trends = ([f"- Heating up: {lst(hot)}.", f"- Cooling off: {lst(cold)}.", ""]
              if d.rnd > 5 else [])  # last 5 equals the season until round 6
    return "\n".join([
        "## Team form\n",
        f"Standings after round {d.rnd}" + (f", with movement from round {d.rnd - 1}" if d.rnd > 1 else "")
        + ". Net rating is points scored minus allowed per 100 possessions; *Trend* is last 5 games minus season.\n",
        table, "",
        *trends,
        f"![Net rating, season vs last 5 games]({chart.name})", "",
    ])


def section_history(d: RoundData, out: Path) -> str:
    if not d.past:
        return ""
    seasons = d.past + [d.season]
    rn = d.rnd
    # league profile through this round in every season
    prof = {}
    for s in seasons:
        ta, tb = P.load("team_advanced", s), P.load("team_boxscores", s)
        sel = lambda x: x[(x["phase"] == d.phase) & (x["round"] <= rn)]  # noqa: E731
        prof[s] = league_profile(sel(tb), sel(ta))
    prof = pd.DataFrame(prof).T
    chart = chart_league(prof, d.season, rn, out / "league.png")

    sizes = []
    for s in d.past:
        g = P.load("games", s)
        g = g[g["phase"] == d.phase]
        sizes.append(f"{season_label(s)} ({g['home_code'].nunique()} teams, {g['round'].max()} rounds)")
    lines = ["## Compared with past seasons\n",
             f"Everything here is through round {rn} of the regular season, so the comparison is like for like. "
             f"Past seasons: {', '.join(sizes)}.\n",
             f"![League profile through round {rn}]({chart.name})", ""]

    cur, past_avg = prof.loc[d.season], prof.loc[d.past].mean()
    lines.append(
        f"- Pace {cur.pace:.1f} vs {past_avg.pace:.1f} average in past seasons; offensive rating "
        f"{cur.ortg:.1f} vs {past_avg.ortg:.1f}; 3-point attempt rate {pct(cur.fg3a_rate)} vs "
        f"{pct(past_avg.fg3a_rate)}; eFG% {pct(cur.efg_pct)} vs {pct(past_avg.efg_pct)}.")
    lines.append("")

    # what past teams with the same record after this round went on to do
    hist = []
    for s in d.past:
        st = P.load("standings", s)
        if st.empty or rn not in set(st["round"]):
            continue
        final = st[st["round"] == st["round"].max()].set_index("team_code")["position"]
        at = st[st["round"] == rn][["team_code", "wins"]].copy()
        at["final_pos"] = at["team_code"].map(final)
        hist.append(at.assign(season=s))
    if hist:
        hist = pd.concat(hist, ignore_index=True)
        cur_st = d.standings[d.standings["round"] == rn]
        window = 1 if rn >= 8 else 0  # early on, one win is a big share of the record
        rows = []
        for w, grp in cur_st.groupby("wins", sort=False):
            pool = hist[(hist["wins"] - w).abs() <= window]
            n = len(pool)
            rows.append((w, [f"{int(w)}-{rn - int(w)}",
                             ", ".join(team_label(c, d.names) for c in grp.sort_values("position")["team_code"]),
                             n,
                             pct((pool["final_pos"] <= DIRECT_PLAYOFF).mean(), 0) if n else "–",
                             pct((pool["final_pos"] <= PLAY_IN).mean(), 0) if n else "–"]))
        rows = [r for _, r in sorted(rows, key=lambda x: -x[0])]
        lines += [
            f"**What past teams with the same record went on to do.** Teams "
            + ("within one win of each record " if window else "with each record ") +
            f"after round {rn} in past seasons, and how many finished top {DIRECT_PLAYOFF} (straight to the "
            f"playoffs) or top {PLAY_IN} (play-in or better). Small samples, so read it as a rough guide.\n",
            md_table(pd.DataFrame(rows, columns=["Record", "Teams now", "Past teams",
                                                 f"Finished top {DIRECT_PLAYOFF}", f"Top {PLAY_IN}"]),
                     "llrrr"), ""]

    # leaders at the same point
    rows = []
    for s in seasons:
        st = P.load("standings", s)
        st = st[st["round"] == rn].sort_values("position")
        pa = P.load("player_advanced", s)
        pa = pa[(pa["phase"] == d.phase) & (pa["round"] <= rn)]
        tot = player_totals(pa, by=["player_id"])
        tot = tot[tot["games"] >= max(3, rn // 2)]
        pir = tot.sort_values("pir_pg", ascending=False)
        pts = tot.sort_values("pts_pg", ascending=False)
        if st.empty or pir.empty:
            continue
        lead = st.iloc[0]
        label = season_label(s) + (" (now)" if s == d.season else "")
        rows.append([label, f"{team_label(lead.team_code, d.names)} {int(lead.wins)}-{int(lead.losses)}",
                     f"{player_label(pir.iloc[0].player_name)} {pir.iloc[0].pir_pg:.1f}",
                     f"{pir.iloc[4].pir_pg:.1f}" if len(pir) >= 5 else "–",
                     f"{player_label(pts.iloc[0].player_name)} {pts.iloc[0].pts_pg:.1f}"])
    if rows:
        lines += [f"**Leaders after round {rn}** (players with at least {max(3, rn // 2)} games)\n",
                  md_table(pd.DataFrame(rows, columns=["Season", "Best record", "PIR per game",
                                                       "5th-best PIR", "Points per game"]), "lllrl"), ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# charts
# --------------------------------------------------------------------------
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK_2,
        "xtick.color": INK_2, "ytick.color": INK_2, "axes.titlesize": 11, "axes.titleweight": "bold",
        "axes.titlecolor": INK, "axes.titlelocation": "left", "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
        "figure.facecolor": "white", "axes.facecolor": "white", "savefig.dpi": 200,
        "legend.frameon": False, "axes.axisbelow": True,
    })
    return plt


def chart_usage_efficiency(d: RoundData, rnd: pd.DataFrame, highlight: list, path: Path) -> Path:
    plt = _plt()
    pts = rnd[(rnd["minutes"] >= SCATTER_MINUTES) & rnd["usg_pct"].notna() & rnd["ts_pct"].notna()]
    hi = pts[pts["player_id"].isin(highlight)]
    lo = pts[~pts["player_id"].isin(highlight)]
    season = d.pa[(d.pa["phase"] == d.phase) & (d.pa["round"] <= d.rnd)]
    lg_ts = season["pts"].sum() / (2 * (season["fga"].sum() + FT_WEIGHT * season["fta"].sum()))

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(lo["usg_pct"], 100 * lo["ts_pct"], s=22, color=CONTEXT, edgecolor="white", linewidth=0.8,
               label=f"Other players ({SCATTER_MINUTES}+ min)", zorder=2)
    ax.scatter(hi["usg_pct"], 100 * hi["ts_pct"], s=48, color=HIGHLIGHT, edgecolor="white", linewidth=1.2,
               label="Top 8 by PIR", zorder=3)
    for r in hi.itertuples():
        last = [w for w in player_label(r.player_name).split() if w.upper().rstrip(".") not in SUFFIXES][-1]
        ax.annotate(f"{last} {int(r.pir)}",
                    (r.usg_pct, 100 * r.ts_pct), xytext=(5, 4), textcoords="offset points",
                    fontsize=8, color=INK, zorder=4)
    ax.axhline(100 * lg_ts, color=INK_2, linewidth=0.8, linestyle="--", zorder=1)
    ax.text(ax.get_xlim()[1], 100 * lg_ts, f" season avg TS% {100 * lg_ts:.0f}", va="bottom", ha="right",
            fontsize=8, color=INK_2)
    ax.set_xlabel("Usage % (share of team possessions used while on court)")
    ax.set_ylabel("True shooting %")
    ax.set_title(f"Round {d.rnd}: who carried the load, and how efficiently", pad=12)
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_form(d: RoundData, f: pd.DataFrame, path: Path) -> Path:
    plt = _plt()
    f = f.sort_values("net_rtg_last5")
    y = np.arange(len(f))
    fig, ax = plt.subplots(figsize=(8, 0.32 * len(f) + 1.4))
    for yi, (code, r) in zip(y, f.iterrows()):
        up = r["net_rtg_last5"] >= r["net_rtg_std"]
        ax.plot([r["net_rtg_std"], r["net_rtg_last5"]], [yi, yi], color=UP if up else DOWN,
                linewidth=2, solid_capstyle="round", zorder=2)
    ax.scatter(f["net_rtg_std"], y, s=36, color=CONTEXT, edgecolor="white", linewidth=1, zorder=3)
    colors = [UP if a >= b else DOWN for a, b in zip(f["net_rtg_last5"], f["net_rtg_std"])]
    ax.scatter(f["net_rtg_last5"], y, s=48, color=colors, edgecolor="white", linewidth=1.2, zorder=4)
    from matplotlib.lines import Line2D
    dot = dict(marker="o", linestyle="", markeredgecolor="white", markersize=7)
    ax.legend(handles=[Line2D([], [], color=CONTEXT, label="Season to date", **dot),
                       Line2D([], [], color=UP, label="Last 5 games, better than season", **dot),
                       Line2D([], [], color=DOWN, label="Last 5 games, worse than season", **dot)],
              loc="lower right", fontsize=8)
    ax.axvline(0, color=INK_2, linewidth=0.8, zorder=1)
    ax.set_yticks(y, [team_label(c, d.names) for c in f.index])
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Net rating (points per 100 possessions, scored minus allowed)")
    ax.set_title(f"Form after round {d.rnd}: last 5 games vs the season", pad=12)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_league(prof: pd.DataFrame, season: str, rnd: int, path: Path) -> Path:
    plt = _plt()
    metrics = [("pace", "Pace (poss / 40 min)", 1, 1), ("ortg", "Offensive rating", 1, 1),
               ("fg3a_rate", "3-point attempt rate", 100, 1), ("efg_pct", "eFG%", 100, 1)]
    fig, axes = plt.subplots(1, 4, figsize=(10, 3.2))
    labels = [season_label(s) for s in prof.index]
    colors = [HIGHLIGHT if s == season else CONTEXT for s in prof.index]
    for ax, (col, title, scale, dg) in zip(axes, metrics):
        vals = prof[col] * scale
        x = np.arange(len(vals))
        ax.plot(x, vals, color=CONTEXT, linewidth=1.2, zorder=2)
        ax.scatter(x, vals, s=[70 if s == season else 44 for s in prof.index], color=colors,
                   edgecolor="white", linewidth=1.2, zorder=3)
        lo, hi = vals.min(), vals.max()
        pad = max((hi - lo) * 0.35, abs(hi) * 0.01)
        ax.set_ylim(lo - pad, hi + pad)
        for xi, v in zip(x, vals):
            ax.annotate(f"{v:.{dg}f}", (xi, v), xytext=(0, 7), textcoords="offset points",
                        ha="center", fontsize=8, color=INK)
        ax.set_xticks(x, labels)
        ax.set_xlim(-0.5, len(x) - 0.5)
        ax.set_title(title, fontsize=9.5)
        ax.tick_params(axis="x", labelsize=7.5, length=0)
        ax.grid(axis="x", visible=False)
    fig.suptitle(f"League profile through round {rnd}, this season (blue) vs past seasons",
                 x=0.01, ha="left", fontsize=11, fontweight="bold", color=INK)
    fig.text(0.01, 0.01, "Each panel's axis is zoomed to its own range; read the labels, not the heights.",
             fontsize=7.5, color=INK_2)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(path)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def round_dir(season: str, rnd: int, phase: str = "RS") -> Path:
    name = f"round-{rnd:02d}" if phase == "RS" else f"{phase.lower()}-round-{rnd:02d}"
    return REPORTS_DIR / season / name


def build_report(season: str | None = None, rnd: int | None = None, phase: str = "RS",
                 out_dir: Path | None = None) -> Path:
    """Write the report for one round and return the path of its README.md."""
    season = season or (available_seasons() or [None])[-1]
    if season is None:
        raise ValueError("no processed data found; run `python -m elstats sync` first")
    rnd = rnd or latest_complete_round(season, phase)
    if rnd is None:
        raise ValueError(f"{season} has no complete {phase} round yet")
    d = load_round(season, rnd, phase)
    out = out_dir or round_dir(season, rnd, phase)
    out.mkdir(parents=True, exist_ok=True)

    dates = d.games["utc_date"]
    when = (f"{dates.min():%a %d %b}" if dates.min().date() == dates.max().date()
            else f"{dates.min():%a %d %b} to {dates.max():%a %d %b %Y}")
    results, _ = section_results(d)
    parts = [
        f"# EuroLeague {season_label(season)}, round {rnd}\n",
        f"*{d.games.iloc[0]['phase_name']}, {len(d.games)} games, {when}. Generated from the official "
        "EuroLeague box scores by `python -m elstats report`.*\n",
        results,
        section_players(d, out),
        section_form(d, out) if phase == "RS" else "",
        section_history(d, out) if phase == "RS" else "",
        "---\n",
        "PIR is the EuroLeague's performance index rating. TS% = points / (2 × (FGA + 0.44 × FTA)). "
        "Usage, ratings and pace are defined in [docs/ADVANCED_STATS.md](../../../docs/ADVANCED_STATS.md).\n",
    ]
    path = out / "README.md"
    path.write_text("\n".join(p for p in parts if p))
    log.info("wrote %s", path)
    return path

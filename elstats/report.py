"""Round report: one web page per round, built from the processed tables.

    python -m elstats report                 # latest complete round of the newest season on disk
    python -m elstats report --round 14      # a specific regular-season round

`python -m elstats refresh` also writes the page for the latest complete round and rebuilds the
site index (see ``site.py``). Pages go to ``site/<season>/round-<nn>.html``.

Sections: the round's results, standout players (best games, biggest jumps over their own
average), team form (standings movement, season vs last-5 net rating) and the same point in
past seasons (league profile, what past teams with the same record went on to do, leaders).
Everything is read from the processed tables, so the report needs no network.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from html import escape

import numpy as np
import pandas as pd

from . import pipeline as P
from . import svg
from .advanced import FT_WEIGHT, player_totals

log = logging.getLogger("elstats")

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
SUFFIXES = {"II", "III", "IV", "V", "JR", "SR"}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _load(table: str, season: str | None) -> pd.DataFrame:
    return P.load(table, season)


def load(table: str, season: str | None = None) -> pd.DataFrame:
    """Cached ``pipeline.load``; a site build reads the same tables for every round."""
    return _load(table, season).copy()


def clear_cache() -> None:
    _load.cache_clear()


def season_label(season: str) -> str:
    y = int(season[1:])
    return f"{y}-{str(y + 1)[-2:]}"


def player_label(name: str) -> str:
    """'MOTLEY, JOHNATHAN' -> 'Johnathan Motley'."""
    if not isinstance(name, str):
        return ""
    last, _, first = name.partition(",")
    words = f"{first.strip()} {last.strip()}".split()
    def word(w):
        if w.upper().rstrip(".") in SUFFIXES:
            return w.title() if w.upper().startswith(("JR", "SR")) else w.upper()
        if len(w) <= 3 and not set(w.upper()) & set("AEIOUY"):  # initials such as TJ or CJ
            return w.upper()
        return w.title()
    return " ".join(word(w) for w in words)


def last_name(name: str) -> str:
    words = [w for w in player_label(name).split() if w.upper().rstrip(".") not in SUFFIXES]
    return words[-1] if words else ""


def team_label(code: str, names: dict[str, str] | None = None) -> str:
    return SHORT.get(code) or (names or {}).get(code, code)


def pct(x, digits=1) -> str:
    return "–" if pd.isna(x) else f"{100 * x:.{digits}f}%"


def num(x, digits=1, sign=False) -> str:
    if pd.isna(x):
        return "–"
    s = f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"
    return s.replace("-", "−")


def html_table(cols: list[str], rows: list[list], align: str | None = None, cls: str = "") -> str:
    """Cells are inserted as-is (already escaped HTML). align: 'l'/'r' per column."""
    align = align or "l" + "r" * (len(cols) - 1)
    a = ["num" if x == "r" else "" for x in align]
    head = "".join(f'<th class="{c}" scope="col">{escape(h)}</th>' for h, c in zip(cols, a))
    body = "".join("<tr>" + "".join(f'<td class="{c}">{v}</td>' for v, c in zip(r, a)) + "</tr>" for r in rows)
    return (f'<div class="table-wrap"><table class="{cls}"><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


def ul(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>" if items else ""


def available_seasons() -> list[str]:
    base = P.DATA_DIR / "processed"
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and (p / "games.parquet").exists())


def complete_rounds(season: str, phase: str = "RS") -> list[int]:
    g = load("games", season)
    g = g[g["phase"] == phase]
    if g.empty:
        return []
    by = g.groupby("round")["played"].agg(["sum", "size"])
    return [int(r) for r in by[by["sum"] == by["size"]].index]


def latest_complete_round(season: str, phase: str = "RS") -> int | None:
    done = complete_rounds(season, phase)
    return max(done) if done else None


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
# data for one round
# --------------------------------------------------------------------------
@dataclass
class RoundData:
    season: str
    phase: str
    rnd: int
    games: pd.DataFrame          # the round's games
    pa: pd.DataFrame             # player_advanced, whole season
    ta: pd.DataFrame             # team_advanced, whole season
    form: pd.DataFrame           # team_form, whole season
    standings: pd.DataFrame      # whole season
    names: dict[str, str]
    past: list[str]              # earlier seasons on disk


def load_round(season: str, rnd: int, phase: str = "RS") -> RoundData:
    games = load("games", season)
    rg = games[(games["phase"] == phase) & (games["round"] == rnd)].sort_values("utc_date")
    if rg.empty:
        raise ValueError(f"{season} has no {phase} round {rnd}")
    if not rg["played"].all():
        log.warning("%s %s round %s is not complete (%d/%d played)", season, phase, rnd,
                    int(rg["played"].sum()), len(rg))
    names = dict(zip(games["home_code"], games["home_name"])) | dict(zip(games["away_code"], games["away_name"]))
    return RoundData(
        season=season, phase=phase, rnd=rnd, games=rg[rg["played"]],
        pa=load("player_advanced", season), ta=load("team_advanced", season),
        form=load("team_form", season), standings=load("standings", season), names=names,
        past=[s for s in available_seasons() if s < season],
    )


def has_games_ahead(season: str) -> bool:
    g = load("games", season)
    return bool((~g["played"] & g["home_code"].notna() & g["away_code"].notna()).any())


def tabs(active: str, *, up: str = "", season: str | None = None) -> str:
    """Site-wide tab bar: Standings, Teams, Player stats, Team stats, Shot chart, Round reports, and
    Predictions and Projections while the latest season has games ahead.

    ``up`` is the path back to the site root ("" or "../"). Season pages link to the same
    season's other tabs; the latest season's standings live at the home page (index.html).
    """
    seasons = available_seasons()
    latest = seasons[-1] if seasons else None
    season = season or latest
    items = [("Standings", f"{up}index.html" if season == latest else f"{up}{season}/standings.html"),
             ("Teams", f"{up}{season}/clubs.html"),
             ("Player stats", f"{up}{season}/players.html"),
             ("Team stats", f"{up}{season}/teams.html"),
             ("Shot chart", f"{up}{season}/shots.html"),
             ("Round reports", f"{up}rounds.html" + (f"#{season}" if season != latest else ""))]
    if latest and has_games_ahead(latest):  # the next round, always the latest season's
        items += [("Predictions", f"{up}{latest}/predictions.html"),
                  ("Projections", f"{up}{latest}/projections.html")]
    elif latest:  # season over: the tab keeps the prediction tracker
        items += [("Predictions", f"{up}{latest}/tracker.html")]
    links = "".join(f'<a href="{h}"{' aria-current="page"' if t == active else ""}>{t}</a>' for t, h in items)
    return (f'<div class="site-bar"><a class="site-name" href="{up}index.html">EuroLeague stats</a>'
            f'<nav class="tabs" aria-label="Sections">{links}</nav>{search_button(up)}{THEME_SWITCH}</div>')


def search_button(up: str = "") -> str:
    """Opens the site-wide search (site.js builds the dialog and loads the index on first use, see search.py)."""
    from .search import index_src
    return (f'<button type="button" class="search-btn" data-index="{index_src(up)}" data-root="{up}" '
            'aria-haspopup="dialog" aria-label="Search players and teams" title="Search players and teams (/)">'
            '<svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" '
            'fill="none" stroke="currentColor" stroke-width="2"/><path d="M13 13l4.5 4.5" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round"/></svg><span class="search-label">Search</span>'
            '<kbd class="search-kbd">/</kbd></button>')


# Light / dark switch, top right of the site bar. site.js wires it up; the inline script in page()
# applies a saved choice before the first paint. Without a saved choice the page follows the system.
THEME_SWITCH = ('<button type="button" class="theme-switch" role="switch" aria-checked="false" '
                'aria-label="Dark mode" title="Dark mode"><span class="theme-icon" aria-hidden="true">☀</span>'
                '<span class="theme-track" aria-hidden="true"><span class="theme-knob"></span></span>'
                '<span class="theme-icon" aria-hidden="true">☾</span></button>')
THEME_BOOT = ("<script>try{var t=localStorage.getItem('elstats-theme');"
              "if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>")


def _section(id_: str, title: str, *body: str) -> str:
    return f'<section id="{id_}"><h2>{escape(title)}</h2>{"".join(body)}</section>'


def _figure(chart: str, caption: str) -> str:
    return f'<figure>{chart}<figcaption>{caption}</figcaption></figure>'


# --------------------------------------------------------------------------
# sections
# --------------------------------------------------------------------------
def section_results(d: RoundData) -> tuple[str, dict]:
    g = d.games
    ta = d.ta[(d.ta["phase"] == d.phase) & (d.ta["round"] == d.rnd)]
    pace = ta.groupby("game_code")["pace"].first()
    pa = d.pa[(d.pa["phase"] == d.phase) & (d.pa["round"] == d.rnd) & (d.pa["minutes"] > 0)]
    top = pa.sort_values("pir", ascending=False).groupby("game_code").head(1).set_index("game_code")

    rows = []
    for r in g.itertuples():
        hs, as_ = int(r.home_score), int(r.away_score)
        home, away = escape(team_label(r.home_code, d.names)), escape(team_label(r.away_code, d.names))
        score = f"{hs}–{as_}" + (f" <small>({r.ot_periods}OT)</small>" if r.ot_periods else "")
        if hs > as_:
            home = f"<strong>{home}</strong>"
        else:
            away = f"<strong>{away}</strong>"
        t = top.loc[r.game_code] if r.game_code in top.index else None
        best = (f"{escape(player_label(t.player_name))} <span class='muted'>{t.team_code}</span> {int(t.pir)}"
                if t is not None else "–")
        rows.append([home, score, away, abs(hs - as_), num(pace.get(r.game_code), 1), best])
    table = html_table(["Home", "Score", "Away", "Margin", "Pace", "Top PIR"], rows, "lrlrrl", "results")

    margins = (g["home_score"] - g["away_score"]).abs()
    home_w = int((g["home_score"] > g["away_score"]).sum())
    season_ta = d.ta[(d.ta["phase"] == d.phase) & (d.ta["round"] <= d.rnd)]
    season_pace = (season_ta["poss"].sum() * 40) / (season_ta["minutes"].sum() / 5)
    round_pace = (ta["poss"].sum() * 40) / (ta["minutes"].sum() / 5)
    closest, biggest = g.loc[margins.idxmin()], g.loc[margins.idxmax()]

    def game_txt(r):
        w, l = (r.home_code, r.away_code) if r.home_score > r.away_score else (r.away_code, r.home_code)
        ws, ls = max(r.home_score, r.away_score), min(r.home_score, r.away_score)
        return escape(f"{team_label(w, d.names)} {int(ws)}–{int(ls)} {team_label(l, d.names)}")

    ot = int((g["ot_periods"] > 0).sum())
    tiles = [("Home record", f"{home_w}–{len(g) - home_w}"), ("Avg margin", f"{margins.mean():.1f}"),
             ("Pace", f"{round_pace:.1f}", f"season {season_pace:.1f}"), ("Overtime", str(ot))]
    tiles_html = '<div class="tiles">' + "".join(
        f'<div class="tile"><div class="tile-label">{t[0]}</div><div class="tile-value">{t[1]}</div>'
        + (f'<div class="tile-sub">{t[2]}</div>' if len(t) > 2 else "") + "</div>" for t in tiles) + "</div>"
    notes = ul([f"Closest: {game_txt(closest)}. Most lopsided: {game_txt(biggest)}."])
    facts = {"closest": game_txt(closest), "biggest": game_txt(biggest), "home_w": home_w, "n": len(g)}
    return _section("results", "Results", tiles_html, table, notes), facts


def section_players(d: RoundData) -> tuple[str, dict]:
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
        rows.append([escape(player_label(r.player_name)), escape(team_label(r.team_code, d.names)),
                     ("W" if r.won else "L") + f" vs {r.opp_code}", f"{r.minutes:.0f}", int(r.pts),
                     int(r.reb), int(r.ast), f"<strong>{int(r.pir)}</strong>", pct(r.ts_pct, 0),
                     num(r.usg_pct, 0), num(r.pir_vs_avg, 1, sign=True)])
    top_table = html_table(["Player", "Team", "Game", "MIN", "PTS", "REB", "AST", "PIR", "TS%", "USG%",
                            "PIR vs avg"], rows, "lll" + "r" * 8, "sortable")

    def who(r):
        return f"<strong>{escape(player_label(r.player_name))}</strong> ({escape(team_label(r.team_code, d.names))})"

    jumps = rnd.dropna(subset=["pir_vs_avg"]).sort_values("pir_vs_avg", ascending=False).head(5)
    jump_lines = [f"{who(r)}: {int(r.pir)} PIR, {int(r.pts)} pts, against an average of "
                  f"{r.prior_pir:.1f} PIR / {r.prior_pts:.1f} pts" for r in jumps.itertuples()]
    dips = rnd.dropna(subset=["pir_vs_avg"])
    dips = dips[dips["prior_pir"] >= 12].sort_values("pir_vs_avg").head(3)
    dip_lines = [f"{who(r)}: {int(r.pir)} PIR in {r.minutes:.0f} min, usually {r.prior_pir:.1f}"
                 for r in dips.itertuples()]

    # historical context for the round's best game
    allpa = load("player_advanced")
    allpa = allpa[allpa["minutes"] > 0]
    top = best.iloc[0]
    share = (allpa["pir"] >= top["pir"]).mean()
    since = season_label(min(allpa["season"]))
    context = (f"<p>{escape(player_label(top.player_name))}'s {int(top.pir)} PIR was the round's best; "
               f"only {100 * share:.1f}% of individual games since {since} reached that.</p>")

    # usage vs efficiency
    season = pa[pa["round"] <= d.rnd]
    lg_ts = season["pts"].sum() / (2 * (season["fga"].sum() + FT_WEIGHT * season["fta"].sum()))
    hi = set(best.head(8)["player_id"])
    pts = rnd[(rnd["minutes"] >= SCATTER_MINUTES) & rnd["usg_pct"].notna() & rnd["ts_pct"].notna()]
    points = [{
        "x": float(r.usg_pct), "y": float(100 * r.ts_pct), "highlight": r.player_id in hi,
        "label": f"{last_name(r.player_name)} {int(r.pir)}" if r.player_id in hi else "",
        "tip": f"{player_label(r.player_name)} ({r.team_code} vs {r.opp_code}) · {int(r.pts)} pts, "
               f"{int(r.pir)} PIR · usage {r.usg_pct:.0f}%, TS {100 * r.ts_pct:.0f}% · {r.minutes:.0f} min",
    } for r in pts.itertuples()]
    chart = svg.scatter(points, x_label="Usage % (share of team possessions used while on court)",
                        y_label="True shooting %", ref_y=100 * lg_ts,
                        ref_label=f"season average TS {100 * lg_ts:.0f}%",
                        title=f"Round {d.rnd} usage vs true shooting")
    legend = ('<div class="legend"><span><i class="sw hi"></i>Top 8 by PIR</span>'
              f'<span><i class="sw base"></i>Other players with {SCATTER_MINUTES}+ minutes</span></div>')

    body = [
        f"<p class='lede'>Best games of the round by PIR (minimum {MIN_MINUTES} minutes). <em>PIR vs avg</em> "
        f"compares with the player's own average before this round (shown once they have {PRIOR_GAMES}+ games). "
        "Click a column to sort.</p>",
        top_table, context,
        _figure(legend + chart, "Who carried the load, and how efficiently. Hover or tap a dot for the line."),
    ]
    if jump_lines:
        body += ["<h3>Biggest jumps over their own average</h3>", ul(jump_lines)]
    if dip_lines:
        body += ["<h3>Quiet rounds from regular producers</h3>",
                 "<p class='muted'>Players averaging 12+ PIR before this round.</p>", ul(dip_lines)]
    facts = {"top": f"{player_label(top.player_name)} {int(top.pir)} PIR"}
    return _section("players", "Standout players", *body), facts


def section_form(d: RoundData) -> tuple[str, dict]:
    st = d.standings
    cur = st[st["round"] == d.rnd].sort_values("position")
    if cur.empty:
        return "", {}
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
            mv = (f"<span class='up'>▲{delta}</span>" if delta > 0
                  else f"<span class='down'>▼{-delta}</span>" if delta < 0 else "<span class='muted'>–</span>")
        fr = f.loc[r.team_code] if r.team_code in f.index else None
        n_std = fr["net_rtg_std"] if fr is not None else np.nan
        n_l5 = fr["net_rtg_last5"] if fr is not None else np.nan
        last5 = "".join(f"<i class='res {'w' if c == 'W' else 'l'}'>{c}</i>"
                        for c in (r.last5_form if isinstance(r.last5_form, str) else ""))
        zone = "z-po" if r.position <= DIRECT_PLAYOFF else "z-pi" if r.position <= PLAY_IN else ""
        rows.append([f"<span class='pos {zone}'>{int(r.position)}</span>",
                     escape(team_label(r.team_code, d.names)), f"{int(r.wins)}–{int(r.losses)}", mv,
                     f"<span class='form'>{last5}</span>", num(r.point_diff, 0, sign=True),
                     num(n_std, 1, sign=True), num(n_l5, 1, sign=True), num(n_l5 - n_std, 1, sign=True)])
    table = html_table(["#", "Team", "W–L", "Move", "Last 5", "Pt diff", "Net rtg (season)",
                        "Net rtg (last 5)", "Trend"], rows, "rlrllrrrr", "sortable standings")

    fr = f.assign(trend=f["net_rtg_last5"] - f["net_rtg_std"])
    hot = fr.sort_values("trend", ascending=False).head(3)
    cold = fr.sort_values("trend").head(3)

    def lst(x):
        return ", ".join(f"{escape(team_label(c, d.names))} ({num(t, 1, sign=True)})"
                         for c, t in zip(x.index, x["trend"]))

    trends = (ul([f"<strong>Heating up:</strong> {lst(hot)}.", f"<strong>Cooling off:</strong> {lst(cold)}."])
              if d.rnd > 5 else "")  # last 5 equals the season until round 6

    ff = f.sort_values("net_rtg_last5", ascending=False)
    chart = svg.dumbbell([{
        "name": team_label(c, d.names), "a": float(r["net_rtg_std"]), "b": float(r["net_rtg_last5"]),
        "tip": f"{team_label(c, d.names)} · season {num(r['net_rtg_std'], 1, sign=True)}, last 5 "
               f"{num(r['net_rtg_last5'], 1, sign=True)} ({int(r['wins_last5'])}–"
               f"{int(min(5, r['games_to_date']) - r['wins_last5'])}) · ORtg {r['ortg_last5']:.1f}, "
               f"DRtg {r['drtg_last5']:.1f} in last 5",
    } for c, r in ff.iterrows()], x_label="Net rating (points per 100 possessions, scored minus allowed)",
        title=f"Net rating after round {d.rnd}, season vs last 5 games")
    legend = ('<div class="legend"><span><i class="sw base"></i>Season to date</span>'
              '<span><i class="sw up"></i>Last 5, better than season</span>'
              '<span><i class="sw down"></i>Last 5, worse than season</span></div>')

    lede = (f"<p class='lede'>Standings after round {d.rnd}"
            + (f", with movement from round {d.rnd - 1}" if d.rnd > 1 else "")
            + f". Top {DIRECT_PLAYOFF} go straight to the playoffs, {DIRECT_PLAYOFF + 1}–{PLAY_IN} to the play-in. "
            "Net rating is points scored minus allowed per 100 possessions; <em>Trend</em> is last 5 games "
            "minus season.</p>")
    leader = cur.iloc[0]
    facts = {"leader": f"{team_label(leader.team_code, d.names)} {int(leader.wins)}–{int(leader.losses)}"}
    return _section("form", "Team form", lede, table, trends,
                    _figure(legend + chart, "Sorted by last-5 net rating. Hover or tap a row for details.")), facts


def section_history(d: RoundData) -> str:
    if not d.past:
        return ""
    seasons = d.past + [d.season]
    rn = d.rnd
    # league profile through this round in every season
    prof = {}
    for s in seasons:
        ta, tb = load("team_advanced", s), load("team_boxscores", s)
        sel = lambda x: x[(x["phase"] == d.phase) & (x["round"] <= rn)]  # noqa: E731
        prof[s] = league_profile(sel(tb), sel(ta))
    prof = pd.DataFrame(prof).T
    labels = [season_label(s) for s in prof.index]
    chart = svg.small_multiples([
        {"title": "Pace", "values": list(prof["pace"]), "fmt": lambda v: f"{v:.1f}"},
        {"title": "Offensive rating", "values": list(prof["ortg"]), "fmt": lambda v: f"{v:.1f}"},
        {"title": "3-point attempt rate", "values": list(100 * prof["fg3a_rate"]), "fmt": lambda v: f"{v:.1f}%"},
        {"title": "eFG%", "values": list(100 * prof["efg_pct"]), "fmt": lambda v: f"{v:.1f}%"},
    ], labels, current=len(labels) - 1, title=f"League profile through round {rn}")

    sizes = []
    for s in d.past:
        g = load("games", s)
        g = g[g["phase"] == d.phase]
        sizes.append(f"{season_label(s)} ({g['home_code'].nunique()} teams, {g['round'].max()} rounds)")
    cur, past_avg = prof.loc[d.season], prof.loc[d.past].mean()
    body = [
        f"<p class='lede'>Everything here is through round {rn} of the regular season, so the comparison is "
        f"like for like. Past seasons: {', '.join(sizes)}.</p>",
        _figure(chart, f"Through round {rn}; this season highlighted. Each panel's axis is zoomed to its own "
                       "range, so read the labels rather than the heights."),
        ul([f"Pace {cur.pace:.1f} vs {past_avg.pace:.1f} on average in past seasons; offensive rating "
            f"{cur.ortg:.1f} vs {past_avg.ortg:.1f}; 3-point attempt rate {pct(cur.fg3a_rate)} vs "
            f"{pct(past_avg.fg3a_rate)}; eFG% {pct(cur.efg_pct)} vs {pct(past_avg.efg_pct)}."]),
    ]

    # what past teams with the same record after this round went on to do
    hist = []
    for s in d.past:
        st = load("standings", s)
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
            rows.append((w, [f"{int(w)}–{rn - int(w)}",
                             escape(", ".join(team_label(c, d.names)
                                              for c in grp.sort_values("position")["team_code"])),
                             n,
                             pct((pool["final_pos"] <= DIRECT_PLAYOFF).mean(), 0) if n else "–",
                             pct((pool["final_pos"] <= PLAY_IN).mean(), 0) if n else "–"]))
        rows = [r for _, r in sorted(rows, key=lambda x: -x[0])]
        body += [
            "<h3>What past teams with the same record went on to do</h3>",
            "<p class='muted'>Teams " + ("within one win of each record " if window else "with each record ")
            + f"after round {rn} in past seasons, and how many finished top {DIRECT_PLAYOFF} (straight to the "
            f"playoffs) or top {PLAY_IN} (play-in or better). Small samples, so read it as a rough guide.</p>",
            html_table(["Record", "Teams now", "Past teams", f"Finished top {DIRECT_PLAYOFF}", f"Top {PLAY_IN}"],
                       rows, "llrrr"),
        ]

    # leaders at the same point
    rows = []
    min_games = max(3, rn // 2)
    for s in seasons:
        st = load("standings", s)
        st = st[st["round"] == rn].sort_values("position")
        pa = load("player_advanced", s)
        pa = pa[(pa["phase"] == d.phase) & (pa["round"] <= rn)]
        tot = player_totals(pa, by=["player_id"])
        tot = tot[tot["games"] >= min_games]
        pir = tot.sort_values("pir_pg", ascending=False)
        pts = tot.sort_values("pts_pg", ascending=False)
        if st.empty or pir.empty:
            continue
        lead = st.iloc[0]
        label = season_label(s) + (" <span class='muted'>(now)</span>" if s == d.season else "")
        rows.append([label, escape(f"{team_label(lead.team_code, d.names)} {int(lead.wins)}–{int(lead.losses)}"),
                     escape(f"{player_label(pir.iloc[0].player_name)} {pir.iloc[0].pir_pg:.1f}"),
                     f"{pir.iloc[4].pir_pg:.1f}" if len(pir) >= 5 else "–",
                     escape(f"{player_label(pts.iloc[0].player_name)} {pts.iloc[0].pts_pg:.1f}")])
    if rows:
        body += [f"<h3>Leaders after round {rn}</h3>",
                 f"<p class='muted'>Players with at least {min_games} games.</p>",
                 html_table(["Season", "Best record", "PIR per game", "5th-best PIR", "Points per game"],
                            rows, "lllrl")]
    return _section("history", "Compared with past seasons", *body)


# --------------------------------------------------------------------------
# page
# --------------------------------------------------------------------------
def render_round(season: str, rnd: int, phase: str = "RS", nav: dict | None = None) -> tuple[str, dict]:
    """HTML for one round page, plus headline facts for the index."""
    d = load_round(season, rnd, phase)
    dates = d.games["utc_date"]
    when = (f"{dates.min():%a %d %b %Y}" if dates.min().date() == dates.max().date()
            else f"{dates.min():%a %d %b} to {dates.max():%a %d %b %Y}")
    results, f1 = section_results(d)
    players, f2 = section_players(d)
    form, f3 = section_form(d) if phase == "RS" else ("", {})
    history = section_history(d) if phase == "RS" else ""
    nav = nav or {}
    links = []
    if nav.get("prev"):
        links.append(f'<a href="{nav["prev"]}">← Round {rnd - 1}</a>')
    links.append('<a href="../rounds.html">All rounds</a>')
    if nav.get("next"):
        links.append(f'<a href="{nav["next"]}">Round {rnd + 1} →</a>')
    toc = "".join(f'<a href="#{i}">{t}</a>' for i, t in (
        ("results", "Results"), ("players", "Players"), ("form", "Form"), ("history", "Past seasons"))
        if (i != "form" or form) and (i != "history" or history))
    title = f"Round {rnd} · EuroLeague {season_label(season)}"
    body = f"""
{tabs("Round reports", up="../", season=season)}
<header class="page-head">
  <nav class="crumbs">{' '.join(links)}</nav>
  <h1>EuroLeague {season_label(season)}, round {rnd}</h1>
  <p class="meta">{escape(str(d.games.iloc[0]['phase_name']))} · {len(d.games)} games · {when}</p>
  <nav class="toc">{toc}</nav>
</header>
<main>{results}{players}{form}{history}</main>
<footer>
  <p>PIR is the EuroLeague's performance index rating. TS% = points ÷ (2 × (FGA + 0.44 × FTA)). Usage,
  ratings and pace are defined in the repo's <code>docs/ADVANCED_STATS.md</code>. Built from the official
  EuroLeague box scores by <code>python -m elstats refresh</code>.</p>
  <nav class="crumbs">{' '.join(links)}</nav>
</footer>"""
    facts = {"season": season, "round": rnd, "when": when, **f1, **f2, **f3}
    return page(title, body, depth=1), facts


# Content hashes of the season data files (site/<season>/data/<name>.js), set as they are written,
# so the pages that load them can ask for ?v=<hash> and browsers refetch them only when they change.
DATA_VERSIONS: dict[tuple[str, str], str] = {}


def write_data_script(season: str, name: str, path, text: str) -> None:
    import hashlib
    path.write_text(text)
    DATA_VERSIONS[(season, name)] = hashlib.sha256(text.encode()).hexdigest()[:10]


def data_src(season: str, name: str) -> str:
    """The URL of a season data file from a page in that season's folder."""
    v = DATA_VERSIONS.get((season, name))
    return f"data/{name}.js" + (f"?v={v}" if v else "")


def page(title: str, body: str, depth: int = 0) -> str:
    up = "../" * depth
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
{THEME_BOOT}
<link rel="stylesheet" href="{up}assets/site.css">
<script defer src="{up}assets/site.js"></script>
</head>
<body>
{body}
<div id="tip" role="tooltip" hidden></div>
</body>
</html>
"""
    return re.sub(r'(assets/[\w-]+\.(?:css|js))"', rf'\1?v={asset_version()}"', html)


@lru_cache(maxsize=1)
def asset_version() -> str:
    """Short hash of the shared CSS and scripts. Asset links carry it as ``?v=``, so a browser that
    cached an older site.css / site.js (GitHub Pages lets them be cached for 10 minutes) fetches the
    new ones as soon as the pages change."""
    import hashlib
    from pathlib import Path
    from . import site
    h = hashlib.sha256((site.CSS + site.JS).encode())
    for f in sorted((Path(__file__).parent / "assets").glob("*.js")):
        h.update(f.read_bytes())
    return h.hexdigest()[:10]

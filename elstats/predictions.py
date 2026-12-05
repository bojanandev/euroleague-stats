"""Predictions page: ``site/<season>/predictions.html``, the next round game by game.

For each game: the predicted winner and win chance, the expected score, recent form, the home
court edge, both teams' ratings, the key matchup (the style factor that moves the expected score
the most, see model.py) and a player to watch on each side. Below the games: how the same model
did on the last complete round and over the season so far, each game predicted only from the
games before it.
"""
from __future__ import annotations

from functools import lru_cache
from html import escape

import pandas as pd

from . import availability as AV
from . import model as M
from . import report as R

DEFENSE_LABEL = {"efg": "shooting allowed (opp. eFG%)", "tov": "turnovers forced (opp. TOV%)",
                 "oreb": "defensive rebounding (opp. OREB%)", "ftr": "fouling (opp. FT rate)"}


@lru_cache(maxsize=None)
def season_backtest(season: str) -> pd.DataFrame:
    return M.backtest([season])


def _names(season: str) -> dict[str, str]:
    g = R.load("games", season)
    return dict(zip(g["home_code"], g["home_name"])) | dict(zip(g["away_code"], g["away_name"]))


def factor_ranks(prof: M.Profiles) -> dict[str, dict[str, int]]:
    """Rank (1 = best) of every team's offense and defense in each factor, ratings and pace."""
    T = prof.teams
    out: dict[str, dict[str, int]] = {t: {} for t in T}
    keys = [(k, M.FACTORS[k][1]) for k in M.FACTORS] + [(f"o_{k}", not M.FACTORS[k][1]) for k in M.FACTORS]
    keys += [("ortg", True), ("drtg", False), ("pace", True), ("f3r", True), ("o_f3r", True)]
    for k, high in keys:
        for i, t in enumerate(sorted(T, key=lambda t: T[t][k], reverse=high)):
            out[t][k] = i + 1
    return out


def players_to_watch(season: str, before: pd.Timestamp) -> dict[str, dict]:
    """Each team's top player by PIR over his last 5 games, among those in the team's last 2 games."""
    pb = R.load("player_boxscores", season)
    g = R.load("games", season)[["game_code", "utc_date"]]
    pb = pb[pb["minutes"] > 0].merge(g, on="game_code")
    pb["utc_date"] = pd.to_datetime(pb["utc_date"], utc=True)
    pb = pb[pb["utc_date"] < before].sort_values("utc_date")
    out = {}
    for team, d in pb.groupby("team_code"):
        recent = d["game_code"].drop_duplicates().tail(2)
        active = set(d.loc[d["game_code"].isin(recent), "player_id"])
        best = None
        for pid, p in d[d["player_id"].isin(active)].groupby("player_id"):
            last = p.tail(5)
            if len(last) < 2:
                continue
            row = {"name": R.player_label(last["player_name"].iloc[-1]), "pir": last["pir"].mean(),
                   "pts": last["pts"].mean(), "reb": last["reb"].mean(), "ast": last["ast"].mean(), "n": len(last)}
            if best is None or row["pir"] > best["pir"]:
                best = row
        if best:
            out[team] = best
    return out


def key_matchup(m: M.Matchup, ranks: dict, names: dict) -> dict:
    """The factor whose expected edge moves one side's points per 100 the most."""
    best = None
    for side, off, de in (("home", m.home, m.away), ("away", m.away, m.home)):
        for k in M.FACTORS:
            val, contrib = m.factors[side][k]
            if best is None or abs(contrib) > abs(best["contrib"]):
                best = {"side": side, "off": off, "def": de, "k": k, "val": val, "contrib": contrib}
    k = best["k"]
    off_rank, def_rank = ranks[best["off"]][k], ranks[best["def"]][f"o_{k}"]
    who = escape(R.team_label(best["off"], names))
    opp = escape(R.team_label(best["def"], names))
    good = best["contrib"] > 0
    pct = 100 * best["val"]
    label = M.FACTORS[k][0]
    text = (f"<strong>{who}</strong> offense, {label} <span class='rk-inline'>#{off_rank}</span> vs "
            f"<strong>{opp}</strong> defense, {DEFENSE_LABEL[k]} <span class='rk-inline'>#{def_rank}</span>. "
            f"Expected {label.split('(')[-1].rstrip(')')} {pct:.1f}%, worth "
            f"{'+' if good else '−'}{abs(best['contrib']):.1f} points per 100 possessions to {who}.")
    return best | {"html": text}


def _date(ts) -> str:
    t = pd.Timestamp(ts).tz_convert("Europe/Berlin")
    return f"{t:%a %d %b}, {t:%H:%M} CET"


def _form(form: str) -> str:
    return '<span class="form">' + "".join(
        f'<i class="res {"w" if c == "W" else "l"}">{c}</i>' for c in form) + "</span>"


def predict_round(season: str) -> dict | None:
    """Everything the page shows for the next round, or None when no game is left to play."""
    games = M.upcoming(season)
    if games.empty:
        return None
    before = M.cutoff(games)
    seasons = [s for s in (f"E{int(season[1:]) - 1}", season) if s in R.available_seasons()]
    prof = M.profiles(M.team_games(seasons), season, before)
    ranks = factor_ranks(prof)
    names = _names(season)
    watch = players_to_watch(season, before)
    absent = AV.absences(season, before)
    out = []
    for g in games.itertuples():
        h, a = g.home_code, g.away_code
        if h not in prof.teams or a not in prof.teams:
            continue
        base = M.matchup(prof, h, a, bool(g.is_neutral_venue))
        m = AV.adjust(base, absent)  # injuries and absences
        out.append({"g": g, "m": m, "base": base, "key": key_matchup(m, ranks, names)})
    return {"phase": games["phase"].iloc[0], "round": int(games["round"].iloc[0]), "games": out, "prof": prof,
            "ranks": ranks, "names": names, "watch": watch, "before": before, "absent": absent}


def _card(x: dict, P: dict) -> str:
    g, m = x["g"], x["m"]
    names, T, ranks, watch = P["names"], P["prof"].teams, P["ranks"], P["watch"]
    h, a = g.home_code, g.away_code
    hn, an = escape(R.team_label(h, names)), escape(R.team_label(a, names))
    ph = m.p_home
    fav, fav_p = (hn, ph) if ph >= 0.5 else (an, 1 - ph)
    sh, sa = round(m.pts["home"]), round(m.pts["away"])
    if sh == sa:
        sh, sa = (sh + 1, sa) if ph >= 0.5 else (sh, sa + 1)

    def side(code):
        t, r = T[code], ranks[code]
        net5 = f"{R.num(t['net5'], 1, sign=True)} net last 5" if "net5" in t else ""
        return (f"<td>{_form(t['form'])} <small>{t['w']}–{t['l']}</small><br><small>{escape(net5)}</small></td>")

    def rate_row(label, key, fmt=lambda v: R.num(v)):
        return (f"<tr><th scope='row'>{label}</th><td class='num'>{fmt(T[h][key])} <small>#{ranks[h][key]}</small></td>"
                f"<td class='num'>{fmt(T[a][key])} <small>#{ranks[a][key]}</small></td></tr>")

    def player(code):
        p = watch.get(code)
        if not p:
            return "<td>–</td>"
        return (f"<td><strong>{escape(p['name'])}</strong><br><small>{p['pir']:.1f} PIR, {p['pts']:.1f} pts, "
                f"{p['reb']:.1f} reb, {p['ast']:.1f} ast (last {p['n']})</small></td>")
    def missing(code):
        v = P["absent"].get(code, [])
        if not v:
            return "<td><small class='muted'>none known</small></td>"
        return "<td>" + "<br>".join(
            f"<strong>{escape(x.name)}</strong>{' (doubtful)' if x.status == 'doubtful' else ''} "
            f"<small>{x.pir:.1f} PIR · {escape(x.why)} · −{x.cost:.1f} pts</small>" for x in v) + "</td>"
    shift = m.margin - x["base"].margin
    absent_note = (f" Absences move the margin {abs(shift):.1f} points toward "
                   f"{hn if shift > 0 else an}." if abs(shift) >= 0.05 else "")
    home_note = ("neutral venue" if g.is_neutral_venue else
                 f"home court worth about {M.HOME_EDGE * m.pace / 100:.1f} points")
    return f"""
<article class="pcard" id="g-{escape(str(g.game_code))}">
  <div class="pcard-head"><span class="muted">{escape(_date(g.utc_date))} · {escape(str(g.venue_name or '').title())}</span></div>
  <div class="pteams">
    <div class="pteam{' fav' if ph >= 0.5 else ''}"><span class="pname">{hn}</span><span class="ppct">{100 * ph:.0f}%</span></div>
    <div class="pscore">{sh}–{sa}</div>
    <div class="pteam right{' fav' if ph < 0.5 else ''}"><span class="ppct">{100 * (1 - ph):.0f}%</span><span class="pname">{an}</span></div>
  </div>
  <div class="pbar" role="img" aria-label="{hn} {100 * ph:.0f}%, {an} {100 * (1 - ph):.0f}%">
    <span style="width:{100 * ph:.1f}%"></span></div>
  <p class="pverdict"><strong>{fav}</strong> to win, {100 * fav_p:.0f}% chance. Expected margin
    {abs(m.margin):.1f} points at a pace of {m.pace:.0f} possessions; {escape(home_note)}.{absent_note}</p>
  <div class="pkey"><span class="k">Key matchup</span> {x['key']['html']}</div>
  <div class="table-wrap"><table class="ptable">
    <thead><tr><th></th><th>{hn}</th><th>{an}</th></tr></thead>
    <tbody>
    <tr><th scope='row'>Form</th>{side(h)}{side(a)}</tr>
    {rate_row('ORTG', 'ortg')}{rate_row('DRTG', 'drtg')}{rate_row('Pace', 'pace')}
    {rate_row('3PA rate', 'f3r', lambda v: f'{100 * v:.0f}%')}
    <tr><th scope='row'>Player to watch</th>{player(h)}{player(a)}</tr>
    <tr><th scope='row'>Out</th>{missing(h)}{missing(a)}</tr>
    </tbody></table></div>
</article>"""


def _record(bt: pd.DataFrame, names: dict) -> tuple[str, str]:
    """(previous round table, season summary) from backtest rows."""
    if bt.empty:
        return "", ""
    rs = bt[bt["phase"] == bt["phase"].iloc[-1]]
    last_round = rs[rs["round"] == rs["round"].max()]
    rows = []
    for r in last_round.itertuples():
        pick = r.home if r.p_home >= 0.5 else r.away
        p = max(r.p_home, 1 - r.p_home)
        res = f"{R.team_label(r.home, names)} {r.home_score}–{r.away_score} {R.team_label(r.away, names)}"
        mark = "<i class='res w'>✓</i>" if r.hit else "<i class='res l'>✗</i>"
        rows.append([escape(res), f"{escape(R.team_label(pick, names))} ({100 * p:.0f}%)",
                     f"{round(r.pts_home)}–{round(r.pts_away)}", mark])
    table = R.html_table(["Result", "Pick", "Expected score", ""], rows, "llrr")
    hits = int(last_round["hit"].sum())
    head = f"<p class='lede'>Round {int(last_round['round'].iloc[0])}: the model picked {hits} of {len(last_round)} winners.</p>"
    n = len(bt)
    err = (bt["actual"] - bt["margin"]).abs().mean()
    conf = bt[(bt["p_home"] >= 0.7) | (bt["p_home"] <= 0.3)]
    summary = (f"<div class='tiles'><div class='tile'><div class='tile-label'>Winners picked</div>"
               f"<div class='tile-value'>{100 * bt['hit'].mean():.0f}%</div><div class='tile-sub'>{int(bt['hit'].sum())} of {n} games</div></div>"
               f"<div class='tile'><div class='tile-label'>When 70%+ sure</div><div class='tile-value'>"
               f"{100 * conf['hit'].mean():.0f}%</div><div class='tile-sub'>{int(conf['hit'].sum())} of {len(conf)} games</div></div>"
               f"<div class='tile'><div class='tile-label'>Margin miss</div><div class='tile-value'>{err:.1f}</div>"
               f"<div class='tile-sub'>points, on average</div></div></div>") if n else ""
    return head + table, summary


def render_predictions(season: str, seasons: list[str]) -> str | None:
    P = predict_round(season)
    if P is None:
        return None
    names = P["names"]
    phase = R_PHASE.get(P["phase"], P["phase"])
    cards = "".join(_card(x, P) for x in P["games"])
    bt = season_backtest(season)
    prev, summary = _record(bt, names)
    body = f"""
{R.tabs("Predictions", up="../", season=season)}
<header class="page-head">
  <h1>Round {P['round']} predictions</h1>
  <p class="meta">EuroLeague {R.season_label(season)} {escape(phase)} · {len(P['games'])} games ·
    from games through {(P['before'] - pd.Timedelta(days=1)):%Y-%m-%d}</p>
  <nav class="toc"><a href="#games">Games</a><a href="#record">Model record</a><a href="tracker.html">Prediction tracker</a></nav>
</header>
<main>
<section id="games">
  <h2>Games</h2>
  <p class="lede">Win chances and expected scores come from each team's recent form (newer games count more),
  home court, its ratings, and its playing style against the opponent's: the four factors each offense brings
  against what the other defense allows. The key matchup is the factor that moves the expected score the most.</p>
  <div class="pcards">{cards}</div>
</section>
<section id="record">
  <h2>Model record</h2>
  <p class="lede">The same model, run for every game this season using only the games before it.</p>
  {summary}
  <h3>Last round</h3>
  {prev or '<p class="muted">No games played yet.</p>'}
  <p><a class="pill" href="tracker.html">Full record, round by round →</a></p>
</section>
</main>
<footer>
  <p>Team profiles weight each game by recency (a game counts half as much as one {M.HALF_LIFE} games newer),
  plus last season's profile, which fades out over the season. Expected points per 100 possessions blend
  ratings (own ORTG + opponent DRTG − league) with the four-factor matchup (own + allowed − league for eFG%,
  TOV%, OREB% and FT rate, turned into points with a regression on every game since 2023-24). Home teams get
  {M.HOME_EDGE} points per 100. Win chance treats the margin as normal with a {M.MARGIN_SD}-point standard deviation.
  Absences: a regular (40%+ of his team's games, 12+ minutes) who missed the team's last {AV.AUTO_MISSED} games
  counts as out, and injury news can be added by hand in <code>data/availability.csv</code>. A missing player
  costs {AV.PIR_POINTS} points of margin per point of his PIR per game (fitted on past games), less for each game he
  has already missed, since recent games already show the team without him. Ranks: #1 is the best offense or defense.
  Built from the official EuroLeague box scores by <code>python -m elstats refresh</code>.</p>
</footer>"""
    return R.page(f"Round {P['round']} predictions · EuroLeague {R.season_label(season)}", body, depth=1)


R_PHASE = {"RS": "regular season", "PI": "play-in", "PO": "playoffs", "FF": "Final Four"}

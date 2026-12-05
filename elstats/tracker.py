"""Prediction tracker: ``site/<season>/tracker.html``, how the published predictions did.

Every site build logs the predictions shown for the next round's unplayed games in
``data/predictions/<season>.csv``. A game's row is rewritten while it is still to be played (the
page updates every night), so once it is played the row holds the last prediction shown before
tip-off. The tracker scores those rows against the results, round by round.

Games played before the log existed have no published prediction on record. For those the
tracker uses the model's backtest (the same model run with only the games before each date) and
marks them as reconstructed, so the record covers the whole season but never passes off a
reconstruction as a prediction made in advance.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from pathlib import Path

import pandas as pd

from . import model as M
from . import pipeline as P
from . import predictions as PR
from . import report as R

COLS = ["game_code", "phase", "round", "home", "away", "p_home", "pts_home", "pts_away", "margin", "made_at"]
BUCKETS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)]


def log_path(season: str) -> Path:
    return P.DATA_DIR / "predictions" / f"{season}.csv"


def read_log(season: str) -> pd.DataFrame:
    p = log_path(season)
    return pd.read_csv(p) if p.exists() else pd.DataFrame(columns=COLS)


def record(season: str, now: datetime | None = None) -> int:
    """Log the predictions for the next round's unplayed games. Returns how many rows were written."""
    pr = PR.predict_round(season)
    if pr is None:
        return 0
    log = read_log(season)
    played = set(R.load("games", season).query("played")["game_code"])
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    new = []
    for x in pr["games"]:
        g, m = x["g"], x["m"]
        if g.game_code in played:
            continue
        new.append({"game_code": int(g.game_code), "phase": g.phase, "round": int(g.round), "home": g.home_code,
                    "away": g.away_code, "p_home": round(m.p_home, 4), "pts_home": round(m.pts["home"], 1),
                    "pts_away": round(m.pts["away"], 1), "margin": round(m.margin, 2), "made_at": stamp})
    if not new:
        return 0
    keep = log[~log["game_code"].isin([r["game_code"] for r in new]) | log["game_code"].isin(played)]
    out = pd.concat([keep, pd.DataFrame(new)], ignore_index=True).sort_values(["round", "game_code"])
    log_path(season).parent.mkdir(parents=True, exist_ok=True)
    out[COLS].to_csv(log_path(season), index=False)
    return len(new)


def scored(season: str) -> pd.DataFrame:
    """Every played game with the prediction on record (``live``) or, before the log, the backtest."""
    g = R.load("games", season)
    g = g[g["played"]][["game_code", "phase", "round", "utc_date", "home_code", "away_code", "home_score", "away_score"]]
    log = read_log(season)
    live = log[log["game_code"].isin(g["game_code"])].assign(source="live")
    bt = PR.season_backtest(season)
    rest = bt[~bt["game_code"].isin(live["game_code"])] if len(bt) else bt
    rest = rest[["game_code", "p_home", "pts_home", "pts_away", "margin"]].assign(source="backtest") if len(rest) else rest
    pred = pd.concat([live[["game_code", "p_home", "pts_home", "pts_away", "margin", "source"]], rest], ignore_index=True)
    d = g.merge(pred, on="game_code", how="inner")
    d["actual"] = d["home_score"] - d["away_score"]
    d["hit"] = (d["p_home"] >= 0.5) == (d["actual"] > 0)
    d["conf"] = d[["p_home"]].assign(q=1 - d["p_home"]).max(axis=1)
    d["miss"] = (d["actual"] - d["margin"]).abs()
    d["brier"] = (d["p_home"] - (d["actual"] > 0).astype(float)) ** 2
    d["utc_date"] = pd.to_datetime(d["utc_date"], utc=True)
    return d.sort_values(["utc_date", "game_code"]).reset_index(drop=True)


# --------------------------------------------------------------------------
# page
# --------------------------------------------------------------------------
def _tile(label: str, value: str, sub: str) -> str:
    return (f"<div class='tile'><div class='tile-label'>{label}</div><div class='tile-value'>{value}</div>"
            f"<div class='tile-sub'>{sub}</div></div>")


def _pct(x: float) -> str:
    return "–" if pd.isna(x) else f"{100 * x:.0f}%"


def _chart(rounds: pd.DataFrame) -> str:
    """Bars: share of winners picked per round. Line: the running share."""
    if rounds.empty:
        return ""
    w, h, ml, mr, mt, mb = 720, 240, 44, 12, 12, 30
    n = len(rounds)
    bw = (w - ml - mr) / n
    sy = lambda v: h - mb - v * (h - mt - mb)  # noqa: E731
    parts = [f'<svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="Winners picked by round">']
    for t in (0, 0.25, 0.5, 0.75, 1):
        parts.append(f'<line class="{"zero" if t == 0 else "grid"}" x1="{ml}" x2="{w - mr}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>'
                     f'<text x="{ml - 6}" y="{sy(t):.1f}" text-anchor="end" dy="0.32em">{int(t * 100)}%</text>')
    pts = []
    for i, r in enumerate(rounds.itertuples()):
        x = ml + bw * (i + 0.5)
        cls = "tr-bar" + (" recon" if r.live == 0 else "")
        tip = (f"Round {r.round}: {r.hits} of {r.games} winners ({_pct(r.acc)}), running {_pct(r.run)}"
               + ("" if r.live else " · reconstructed") + (" · partly reconstructed" if 0 < r.live < r.games else ""))
        parts.append(f'<g class="mark" tabindex="0" data-tip="{escape(tip)}"><rect class="hit" x="{x - bw / 2:.1f}" y="{mt}" '
                     f'width="{bw:.1f}" height="{h - mt - mb}"/><rect class="{cls}" x="{x - bw * 0.3:.1f}" y="{sy(r.acc):.1f}" '
                     f'width="{bw * 0.6:.1f}" height="{max(1, sy(0) - sy(r.acc)):.1f}" rx="2"/></g>')
        if n <= 20 or i % 2 == 0:
            parts.append(f'<text x="{x:.1f}" y="{h - mb + 16}" text-anchor="middle">{r.round}</text>')
        pts.append(f"{x:.1f} {sy(r.run):.1f}")
    parts.append(f'<path class="tr-run" d="M {" L ".join(pts)}"/>')
    parts.append(f'<line class="ref" x1="{ml}" x2="{w - mr}" y1="{sy(0.5):.1f}" y2="{sy(0.5):.1f}"/>')
    parts.append("</svg>")
    return '<div class="chart-wrap">' + "".join(parts) + "</div>"


def render_tracker(season: str, seasons: list[str]) -> str | None:
    d = scored(season)
    if d.empty:
        return None
    g = R.load("games", season)
    names = dict(zip(g["home_code"], g["home_name"])) | dict(zip(g["away_code"], g["away_name"]))
    t = lambda c: escape(R.team_label(c, names))  # noqa: E731
    live = d[d["source"] == "live"]
    conf = d[d["conf"] >= 0.7]
    tiles = ("<div class='tiles'>"
             + _tile("Winners picked", _pct(d["hit"].mean()), f"{int(d['hit'].sum())} of {len(d)} games")
             + _tile("Published picks", _pct(live["hit"].mean()) if len(live) else "–",
                     f"{int(live['hit'].sum())} of {len(live)} logged before tip-off" if len(live) else "logging starts with the next round")
             + _tile("When 70%+ sure", _pct(conf["hit"].mean()), f"{int(conf['hit'].sum())} of {len(conf)} games")
             + _tile("Margin miss", f"{d['miss'].mean():.1f}", "points, on average")
             + _tile("Brier score", f"{d['brier'].mean():.3f}", "0 is perfect, 0.25 a coin flip")
             + "</div>")

    # by round, in the order the rounds were played
    d["key"] = d["phase"] + d["round"].astype(str)
    rows, run_h, run_n = [], 0, 0
    for key, r in d.groupby("key", sort=False):
        run_h += int(r["hit"].sum()); run_n += len(r)
        rows.append({"phase": r["phase"].iloc[0], "round": int(r["round"].iloc[0]), "games": len(r), "hits": int(r["hit"].sum()),
                     "acc": r["hit"].mean(), "run": run_h / run_n, "miss": r["miss"].mean(), "live": int((r["source"] == "live").sum()),
                     "d": r})
    rounds = pd.DataFrame(rows)
    phase_name = {"RS": "", "PI": "Play-in ", "PO": "Playoffs ", "FF": "Final Four "}
    table_rows = []
    for r in reversed(rows):
        src = "published" if r["live"] == r["games"] else "reconstructed" if r["live"] == 0 else "partly reconstructed"
        table_rows.append([f"{phase_name.get(r['phase'], '')}{r['round']}", f"{r['hits']} of {r['games']}", _pct(r["acc"]),
                           _pct(r["run"]), f"{r['miss']:.1f}", f"<span class='muted'>{src}</span>"])
    by_round = R.html_table(["Round", "Winners", "Hit rate", "Season so far", "Margin miss", "Picks"], table_rows, "lrrrrl")

    # calibration
    cal = []
    for lo, hi in BUCKETS:
        b = d[(d["conf"] >= lo) & (d["conf"] < hi)]
        if len(b):
            cal.append([f"{int(lo * 100)}–{min(100, int(hi * 100))}%", str(len(b)), _pct(b["conf"].mean()), _pct(b["hit"].mean())])
    calib = R.html_table(["Win chance given", "Games", "Average chance", "Picks right"], cal, "lrrr")

    # every game, newest round first
    details = []
    for r in reversed(rows):
        lines = []
        for x in r["d"].itertuples():
            pick = x.home_code if x.p_home >= 0.5 else x.away_code
            mark = "<i class='res w'>✓</i>" if x.hit else "<i class='res l'>✗</i>"
            src = "" if x.source == "live" else " <span class='muted'>(reconstructed)</span>"
            lines.append([f"{t(x.home_code)} {x.home_score}–{x.away_score} {t(x.away_code)}",
                          f"{t(pick)} ({100 * x.conf:.0f}%){src}", f"{round(x.pts_home)}–{round(x.pts_away)}", mark])
        details.append(f"<details class='filters'><summary><span class='filters-title'>Round {r['round']}</span> "
                       f"<span class='muted'>· {r['hits']} of {r['games']}</span></summary>"
                       + R.html_table(["Result", "Pick", "Expected score", ""], lines, "llrr") + "</details>")

    back = '<a href="predictions.html">← Next round predictions</a>' if R.has_games_ahead(season) else ""
    body = f"""
{R.tabs("Predictions", up="../", season=season)}
<header class="page-head">
  <nav class="crumbs">{back}</nav>
  <h1>Prediction tracker <span class="muted">{R.season_label(season)}</span></h1>
  <p class="meta">{len(d)} games scored, through round {rows[-1]['round']}</p>
  <nav class="toc"><a href="#summary">Summary</a><a href="#rounds">By round</a><a href="#calibration">Calibration</a><a href="#games">Every game</a></nav>
</header>
<main>
<section id="summary">
  <h2>Summary</h2>
  {tiles}
  <figure>{_chart(rounds)}
  <figcaption>Bars: share of winners picked in each round (lighter bars are reconstructed). Line: the season so far.
  Dashed line: 50%, a coin flip.</figcaption></figure>
</section>
<section id="rounds"><h2>By round</h2>{by_round}</section>
<section id="calibration">
  <h2>Calibration</h2>
  <p class="lede">When the model gives a team a 70% chance, it should be right about 7 times in 10.</p>
  {calib}
</section>
<section id="games"><h2>Every game</h2>{''.join(details)}</section>
</main>
<footer>
  <p>Published picks are the predictions the site showed for each game, logged every night until tip-off
  (<code>data/predictions/{season}.csv</code>). Games played before logging began are reconstructed: the same model run
  with only the games before each date, which is what it would have shown. Margin miss = the average gap between the
  expected and the real margin. Brier score = the average squared gap between the win chance and the result (1 or 0).
  Built by <code>python -m elstats refresh</code>.</p>
</footer>"""
    return R.page(f"Prediction tracker · EuroLeague {R.season_label(season)}", body, depth=1)

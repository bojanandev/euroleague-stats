"""Team cards on the standings page, and one page per team.

    team_cards()                           every team as a card, in standings order, with its
                                           offensive, defensive and net rating ranks: the default
                                           (Teams) view of the standings page (see standings.py)
    site/<season>/clubs.html               redirect to standings.html (the old Teams tab)
    site/<season>/team-<CODE>.html         the team's page: player stats tab (default)
    site/<season>/team-<CODE>-shots.html   the team's page: shot chart tab
    site/<season>/team-<CODE>-lineups.html the team's page: lineups and on/off tab (see lineups.py)
    site/<season>/data/{players,shots}.js  the season's player and shot rows, shared by the team pages

The team pages reuse the season pages' scripts (assets/players.js, assets/shots.js) with the
team fixed, so their tables, charts and filters work the same way. Ratings come from summed
regular-season totals (docs/ADVANCED_STATS.md): ORTG / DRTG = points scored / allowed per 100
possessions, net = ORTG − DRTG.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

from . import lineups as LU
from . import players as PL
from . import report as R
from . import shots as SH
from . import standings as ST
from .teams import team_game_rows


def crests(season: str, dark: bool = False) -> dict[str, str]:
    """Club code -> crest image URL for light backgrounds (data/processed/<season>/crests.json), or with
    ``dark`` the crests made for dark backgrounds (crests-dark.json, only clubs that have one). {} if not fetched."""
    from .pipeline import processed_dir
    from .client import read_json
    path = processed_dir(season) / ("crests-dark.json" if dark else "crests.json")
    return read_json(path) if path.exists() else {}


def logos(season: str) -> dict[str, list]:
    """Club code -> [light crest URL, dark crest URL or None]: what the standings page needs for both themes."""
    light, dark = crests(season), crests(season, dark=True)
    return {c: [u, dark.get(c)] for c, u in light.items()}


def logo_html(light: str | None, dark: str | None = None, cls: str = "tcard-logo", size: int = 28) -> str:
    """The club crest. With a dark-background version, both are written and the theme shows one (see site.css);
    without one, the light crest sits on a light tile in dark mode so dark logos stay visible."""
    if not light:
        return f'<span class="crest {cls}"></span>'
    def img(url: str, extra: str) -> str:
        return (f'<img class="crest {cls}{extra}" src="{escape(url)}" alt="" width="{size}" height="{size}"'
                ' loading="lazy" onerror="this.style.visibility=\'hidden\'">')
    if not dark:
        return img(light, "")
    return img(light, " crest-light") + img(dark, " crest-dark")


def club_file(code: str, tab: str = "players") -> str:
    return f"team-{code}.html" if tab == "players" else f"team-{code}-{tab}.html"


def club_table(season: str) -> list[dict]:
    """One dict per team, in the order of the latest official regular-season standings."""
    cols, rows, names = team_game_rows(season)
    C = {c: i for i, c in enumerate(cols)}
    tot: dict[str, dict] = {}
    for r in rows:
        if r[C["phase"]] != "RS":
            continue
        t = tot.setdefault(r[C["team"]], {"poss": 0.0, "pts": 0, "o_pts": 0, "min": 0.0})
        t["poss"] += r[C["poss"]] or 0
        t["pts"] += r[C["pts"]]
        t["o_pts"] += r[C["o_pts"]]
        t["min"] += r[C["min"]]
    for t in tot.values():
        p = t["poss"]
        t["ortg"] = 100 * t["pts"] / p if p else float("nan")
        t["drtg"] = 100 * t["o_pts"] / p if p else float("nan")
        t["net"] = t["ortg"] - t["drtg"]
        t["pace"] = 40 * p / t["min"] if t["min"] else float("nan")
    for key, best_high in (("ortg", True), ("drtg", False), ("net", True), ("pace", True)):
        order = sorted(tot, key=lambda c: tot[c][key], reverse=best_high)
        for i, c in enumerate(order):
            tot[c][f"{key}_rank"] = i + 1

    st = ST.standings_data(season)
    table = st["table"]
    last = max((r[0] for r in table), default=None)
    latest = sorted((r for r in table if r[0] == last), key=lambda r: r[2])
    out = []
    seen = set()
    for r in latest:
        _, code, pos, w, l, pf, pa, home, away, l10, form = r
        out.append({"code": code, "pos": pos, "w": w, "l": l, "pf": pf, "pa": pa, "home": home, "away": away,
                    "form": form, "round": last} | tot.get(code, {}))
        seen.add(code)
    for code in sorted(set(tot) - seen):  # no standings yet (e.g. before round 1 is official)
        out.append({"code": code, "pos": None, "round": last} | tot[code])
    for t in out:
        t["name"] = names.get(t["code"], t["code"])
        t["short"] = R.team_label(t["code"], names)
    return out


def _zone(pos: int | None) -> str:
    if not pos:
        return ""
    return "z-po" if pos <= R.DIRECT_PLAYOFF else "z-pi" if pos <= R.PLAY_IN else ""


def _form(form: str | None) -> str:
    if not form:
        return ""
    return '<span class="form">' + "".join(
        f'<i class="res {"w" if c == "W" else "l"}">{c}</i>' for c in form if c in "WL") + "</span>"


def _rank(label: str, value: float, rank: int | None, n: int, sign: bool = False) -> str:
    cls = "" if rank is None else "good" if rank <= 4 else "bad" if rank > n - 4 else ""
    v = R.num(value, 1, sign=sign)
    r = f"#{rank}" if rank else "–"
    return (f'<div class="rk {cls}"><span class="rk-label">{label}</span>'
            f'<span class="rk-num">{r}</span><span class="rk-val">{v}</span></div>')


def _ranks(t: dict, n: int) -> str:
    return ('<div class="ranks">' + _rank("Offense", t.get("ortg", float("nan")), t.get("ortg_rank"), n)
            + _rank("Defense", t.get("drtg", float("nan")), t.get("drtg_rank"), n)
            + _rank("Net", t.get("net", float("nan")), t.get("net_rank"), n, sign=True) + "</div>")


def team_cards(season: str, prefix: str = "") -> str:
    """The Teams view of the standings page: every team as a card, in standings order, linking to its page.
    ``prefix`` is the path from the page to the season folder ("" on site/<season>/, "<season>/" on the home page)."""
    teams = club_table(season)
    crest = logos(season)
    n = len(teams)
    cards = []
    for t in teams:
        pos = t.get("pos")
        rec = f'{t["w"]}–{t["l"]}' if pos else ""
        cards.append(
            f'<a class="card tcard" href="{prefix}{club_file(t["code"])}">'
            f'<div class="tcard-head"><span class="pos {_zone(pos)}">{pos or "–"}</span>'
            f'{logo_html(*crest.get(t["code"], [None, None]))}<span class="card-title">{escape(t["short"])}</span><span class="tcard-rec">{rec}</span></div>'
            f'{_ranks(t, n)}<div class="tcard-foot">{_form(t.get("form"))}</div></a>')
    return f"""<div class="legend"><span><i class="sw zone-po"></i>Playoffs (1–{R.DIRECT_PLAYOFF})</span>
  <span><i class="sw zone-pi"></i>Play-in ({R.DIRECT_PLAYOFF + 1}–{R.PLAY_IN})</span>
  <span><i class="sw good"></i>Top 4</span><span><i class="sw bad"></i>Bottom 4</span></div>
<div class="cards team-cards">{''.join(cards)}</div>
<p class="muted">Pick a team for its player stats, shot chart and lineups.</p>"""


CARDS_NOTE = """Offense = ORTG, points scored per 100 possessions. Defense = DRTG, points allowed per 100 possessions (lower is
  better, so #1 is the best defense). Net = ORTG − DRTG. Ratings and ranks use regular-season games, from summed
  totals. Possessions = FGA + 0.44 × FTA − OREB + TOV, averaged with the opponent's estimate for each game."""


def render_clubs(season: str, seasons: list[str]) -> str:
    """clubs.html was the Teams tab; its cards now open the standings page. Kept as a redirect so old links work."""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Teams · EuroLeague {R.season_label(season)}</title>
<meta http-equiv="refresh" content="0; url=standings.html">
<link rel="canonical" href="standings.html"></head>
<body><p>The teams are on the <a href="standings.html">standings page</a> now.</p></body></html>
"""


def _team_head(season: str, t: dict, n: int, tab: str, seasons_with: list[str]) -> str:
    opts = "".join(f'<option value="../{s}/{club_file(t["code"], tab)}"{" selected" if s == season else ""}>'
                   f'{R.season_label(s)}</option>' for s in sorted(seasons_with, reverse=True))
    pos = t.get("pos")
    bits = []
    if pos:
        bits.append(f'#{pos} after round {t["round"]} · {t["w"]}–{t["l"]}')
        if t.get("home"):
            bits.append(f'home {t["home"]}, away {t["away"]}')
    if t.get("pace_rank"):
        bits.append(f'pace {R.num(t["pace"])} (#{t["pace_rank"]})')
    cur = ' aria-current="page"'
    subtabs = "".join(f'<a href="{club_file(t["code"], k)}"{cur if k == tab else ""}>{label}</a>'
                      for k, label in (("players", "Player stats"), ("shots", "Shot chart"), ("lineups", "Lineups")))
    return f"""
{R.tabs("Standings", up="../", season=season)}
<header class="page-head">
  <nav class="crumbs"><a href="standings.html">← All teams</a></nav>
  <h1>{escape(t["short"])} <span class="muted">{R.season_label(season)}</span></h1>
  <p class="meta">{escape(" · ".join(bits))} {_form(t.get("form"))}</p>
  {_ranks(t, n)}
  <nav class="subtabs" aria-label="Team sections">{subtabs}</nav>
</header>""", opts


def render_team(season: str, code: str, tab: str, teams: list[dict], seasons_with: list[str],
                stints=None) -> str:
    t = next(x for x in teams if x["code"] == code)
    head, opts = _team_head(season, t, len(teams), tab, seasons_with)
    if tab == "lineups":
        import json
        blob = json.dumps(LU.team_data(season, code, stints), separators=(",", ":")).replace("</", "<\\/")
        body = f"""{head}
{LU.main_html(opts)}
<script type="application/json" id="lineup-data">{blob}</script>
<script defer src="../assets/lineups.js"></script>"""
        return R.page(f"{t['short']} lineups · EuroLeague {R.season_label(season)}", body, depth=1)
    if tab == "players":
        main, script, title = PL.main_html(opts, code), "players", "player stats"
    else:
        main, script, title = SH.main_html(opts, code), "shots", "shot chart"
    extra = '\n<script defer src="../assets/playercard.js"></script>' if tab == "players" else ""
    body = f"""{head}
{main}
<script defer src="{R.data_src(season, script)}"></script>
<script defer src="../assets/{script}.js"></script>{extra}"""
    return R.page(f"{t['short']} {title} · EuroLeague {R.season_label(season)}", body, depth=1)


def write_data(season: str, site_dir: Path) -> None:
    """The season's shared player and shot rows (data/players.js, data/shots.js)."""
    out = site_dir / season / "data"
    out.mkdir(parents=True, exist_ok=True)
    PL.write_data(season, out / "players.js")
    SH.write_data(season, out / "shots.js")


def build(season: str, seasons: list[str], site_dir: Path) -> list[Path]:
    """Write the Teams page and every team's tabs for one season (the shared data files first, unless already written)."""
    out = site_dir / season
    if (season, "shots") not in R.DATA_VERSIONS:
        write_data(season, site_dir)
    written = [out / "clubs.html"]
    (out / "clubs.html").write_text(render_clubs(season, seasons))
    teams = club_table(season)
    present = {s: set(R.load("games", s)["home_code"]) for s in seasons}
    stints = LU.stints(season)
    for t in teams:
        with_team = [s for s in seasons if t["code"] in present[s]]
        for tab in ("players", "shots", "lineups"):
            p = out / club_file(t["code"], tab)
            p.write_text(render_team(season, t["code"], tab, teams, with_team, stints))
            written.append(p)
    return written

"""One-off feasibility probe: can a GitHub Actions runner reach NBA data sources?"""
import time, requests
from nba_api.stats.endpoints import (leaguegamefinder, boxscoretraditionalv3, boxscoreadvancedv3,
    playbyplayv3, shotchartdetail, leaguedashlineups)

def probe(name, fn):
    t = time.time()
    try:
        out = fn()
        print(f"OK   {name:24s} {time.time()-t:5.1f}s  {out}", flush=True)
    except Exception as e:
        print(f"FAIL {name:24s} {time.time()-t:5.1f}s  {type(e).__name__}: {str(e)[:150]}", flush=True)
    time.sleep(2)

S = "2025-26"
G = "0022500001"
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.nba.com/"}

def cdn(path):
    r = requests.get("https://cdn.nba.com/static/json/" + path, headers=H, timeout=30)
    r.raise_for_status()
    return r

def sched():
    global G
    d = cdn("staticData/scheduleLeagueV2.json").json()
    games = [g for day in d["leagueSchedule"]["gameDates"] for g in day["games"] if g["gameStatus"] == 3]
    G = games[-1]["gameId"]
    return f"season {d['leagueSchedule']['seasonYear']}, {len(games)} finished games, latest {G}"
probe("cdn schedule", sched)
probe("cdn scoreboard today", lambda: f"{len(cdn('liveData/scoreboard/todaysScoreboard_00.json').json()['scoreboard']['games'])} games")
probe("cdn boxscore", lambda: f"{len(cdn(f'liveData/boxscore/boxscore_{G}.json').json()['game']['homeTeam']['players'])} home players")
def pbp():
    a = cdn(f"liveData/playbyplay/playbyplay_{G}.json").json()["game"]["actions"]
    shots = [x for x in a if x.get("isFieldGoal")]
    return f"{len(a)} actions, {len(shots)} shots, shot has x/y: {'x' in shots[0] and 'y' in shots[0]}"
probe("cdn playbyplay", pbp)
probe("cdn old boxscore 2023-24", lambda: f"HTTP {cdn('liveData/boxscore/boxscore_0022300001.json').status_code}")

probe("stats leaguegamefinder", lambda: f"{len(leaguegamefinder.LeagueGameFinder(season_nullable=S, league_id_nullable='00', timeout=30).get_data_frames()[0])} rows")
probe("stats boxscoretraditional", lambda: f"{len(boxscoretraditionalv3.BoxScoreTraditionalV3(game_id=G, timeout=30).get_data_frames()[0])} rows")
probe("stats boxscoreadvanced", lambda: f"{len(boxscoreadvancedv3.BoxScoreAdvancedV3(game_id=G, timeout=30).get_data_frames()[0])} rows")
probe("stats playbyplayv3", lambda: f"{len(playbyplayv3.PlayByPlayV3(game_id=G, timeout=30).get_data_frames()[0])} rows")
probe("stats shotchartdetail", lambda: f"{len(shotchartdetail.ShotChartDetail(team_id=0, player_id=0, game_id_nullable=G, context_measure_simple='FGA', timeout=30).get_data_frames()[0])} shots")
probe("stats leaguedashlineups", lambda: f"{len(leaguedashlineups.LeagueDashLineups(season=S, timeout=30).get_data_frames()[0])} lineups")

"""One-off feasibility probe: can a GitHub Actions runner reach college basketball data sources?
ESPN (site.api.espn.com), NCAA (data.ncaa.com), CollegeBasketballData (api.collegebasketballdata.com).
Few, spaced requests. Results are printed and written to probe-results/cbb.txt."""
import os, time, json, requests

LINES = []
def log(s):
    print(s, flush=True); LINES.append(s)

def probe(name, fn):
    t = time.time()
    try:
        out = fn()
        log(f"OK   {name:28s} {time.time()-t:5.1f}s  {out}")
    except Exception as e:
        log(f"FAIL {name:28s} {time.time()-t:5.1f}s  {type(e).__name__}: {str(e)[:200]}")
    time.sleep(3)

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
DAY = "20261203"  # a weekday with a full D1 slate

def get(url, **kw):
    r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=30, **kw)
    r.raise_for_status()
    return r.json()

# ---------- ESPN ----------
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball"
EID = None
def espn_scoreboard():
    global EID
    d = get(f"{ESPN}/scoreboard", params={"dates": DAY, "groups": 50, "limit": 400})
    ev = [e for e in d["events"] if e["status"]["type"]["completed"]]
    EID = ev[0]["id"]
    return f"{len(d['events'])} D1 events on {DAY}, {len(ev)} final, e.g. {EID} {ev[0]['name']}"
def espn_summary():
    d = get(f"{ESPN}/summary", params={"event": EID})
    bs = d.get("boxscore", {})
    pl = bs.get("players", [])
    nplayers = sum(len(t["statistics"][0]["athletes"]) for t in pl) if pl else 0
    labels = pl[0]["statistics"][0]["labels"] if pl else []
    plays = d.get("plays", [])
    shots = [p for p in plays if p.get("shootingPlay")]
    coord = [p["coordinate"] for p in shots if p.get("coordinate")]
    sample = coord[:2]
    onc = any("onCourt" in json.dumps(p) or "participants" in p for p in plays[:50])
    return (f"keys={sorted(d.keys())}; box players={nplayers} cols={labels}; plays={len(plays)}, "
            f"shooting plays={len(shots)}, with coordinate={len(coord)} sample={sample}; "
            f"play has participants={onc}; sample play keys={sorted(plays[0].keys()) if plays else None}")
probe("espn scoreboard", espn_scoreboard)
probe("espn summary (box+plays)", espn_summary)
probe("espn old season 2023-24", lambda: f"{len(get(f'{ESPN}/scoreboard', params={'dates': '20240310', 'groups': 50, 'limit': 400})['events'])} events on 2024-03-10")

# ---------- NCAA ----------
NCAA = "https://data.ncaa.com/casablanca"
NID = None
def ncaa_scoreboard():
    global NID
    d = get(f"{NCAA}/scoreboard/basketball-men/d1/{DAY[:4]}/{DAY[4:6]}/{DAY[6:]}/scoreboard.json")
    games = d["games"]
    fin = [g["game"] for g in games if g["game"].get("gameState") == "final"]
    NID = (fin or [games[0]["game"]])[0]["url"].rstrip("/").split("/")[-1]
    return f"{len(games)} games, {len(fin)} final, e.g. {NID}"
probe("ncaa scoreboard", ncaa_scoreboard)
probe("ncaa boxscore", lambda: f"keys={list(get(f'{NCAA}/game/{NID}/boxscore.json').keys())[:8]}")
def ncaa_pbp():
    d = get(f"{NCAA}/game/{NID}/pbp.json")
    s = json.dumps(d)
    return f"keys={list(d.keys())[:8]}, bytes={len(s)}, has x/y={'\"x\"' in s or 'xCoord' in s}"
probe("ncaa pbp", ncaa_pbp)

# ---------- CollegeBasketballData ----------
CB = "https://api.collegebasketballdata.com"
KEY = os.environ.get("CBBD_API_KEY", "")
H = {"Authorization": f"Bearer {KEY}"} if KEY else {}
def cbbd_reach():
    r = requests.get(f"{CB}/teams", headers={**UA, **H}, timeout=30)
    return f"HTTP {r.status_code} (key set: {bool(KEY)}), {r.text[:120]!r}"
probe("cbbd reachability", cbbd_reach)
if KEY:
    CID = None
    def cbbd_games():
        global CID
        d = get(f"{CB}/games", headers=H, params={"season": 2027, "startDateRange": "2026-12-03", "endDateRange": "2026-12-04"})
        fin = [g for g in d if g.get("status") == "final"]
        CID = (fin or d)[0]["id"]
        return f"{len(d)} games, {len(fin)} final, e.g. {CID}, keys={sorted(d[0].keys())[:15]}"
    probe("cbbd games", cbbd_games)
    probe("cbbd player box", lambda: (lambda d: f"{len(d)} team rows, keys={sorted(d[0].keys())[:12]}")(get(f"{CB}/games/players", headers=H, params={"season": 2027, "startDateRange": "2026-12-03", "endDateRange": "2026-12-04"})))
    def cbbd_plays():
        d = get(f"{CB}/plays/game/{CID}", headers=H)
        shots = [p for p in d if p.get("shootingPlay")]
        loc = [p.get("shotInfo") for p in shots if p.get("shotInfo")]
        return f"{len(d)} plays, {len(shots)} shots, shotInfo sample={loc[:1]}, onFloor in play={'onFloor' in d[0]}"
    probe("cbbd plays", cbbd_plays)
    probe("cbbd lineups", lambda: (lambda d: f"{len(d)} lineups, keys={sorted(d[0].keys())[:12] if d else None}")(get(f"{CB}/lineups/game/{CID}", headers=H)))

os.makedirs("probe-results", exist_ok=True)
open("probe-results/cbb.txt", "w").write("\n".join(LINES) + "\n")

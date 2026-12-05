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

def espn_detail():
    d = get(f"{ESPN}/summary", params={"event": EID})
    plays = d["plays"]
    types = {}
    for p in plays: types[p["type"]["text"]] = types.get(p["type"]["text"], 0) + 1
    sub = [p for p in plays if "ubstitution" in p["type"]["text"] or "enters" in p.get("text", "")]
    a0 = d["boxscore"]["players"][0]["statistics"][0]["athletes"][0]
    return (f"play types={types}; subs sample={[(p['text'], p.get('participants')) for p in sub[:2]]}; "
            f"box athlete keys={sorted(a0.keys())}, starter={a0.get('starter')}; shot sample={[(p['text'], p['coordinate']) for p in plays if p.get('shootingPlay')][:3]}")
probe("espn scoreboard", espn_scoreboard)
probe("espn play detail", espn_detail)

os.makedirs("probe-results", exist_ok=True)
open("probe-results/cbb.txt", "w").write("\n".join(LINES) + "\n")

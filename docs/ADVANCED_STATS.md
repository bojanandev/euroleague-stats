# Advanced stats

Computed in `elstats/advanced.py` from the box scores every time a season is built, so a
`refresh` after a gameday recalculates them. They're stored next to the base tables in
`data/processed/<season>/` and load the same way: `load("team_form", "E2026")`.

The formulas are the standard box-score estimates (Dean Oliver, as used by Basketball-Reference),
adapted to 40-minute games. Percentages stored as fractions (0.55) are marked *fraction*; those
stored as 0-100 are marked *%*.

## Building blocks

- **FGA** = 2PA + 3PA, **FGM** = 2PM + 3PM
- **Team possessions** = FGA + 0.44 × FTA − OREB + TOV
- **Game possessions (`poss`)** = average of both teams' estimates, so a team's ORtg equals its
  opponent's DRtg. Team totals include team (non-player) rebounds and turnovers.
- **Share on court** = player minutes ÷ (team minutes ÷ 5)

## team_advanced (one row per team per game)

| column | formula |
|---|---|
| poss | game possessions |
| pace | possessions per 40 minutes = poss × 40 ÷ (team minutes ÷ 5) |
| ortg / drtg | points scored / allowed per 100 possessions |
| net_rtg | ortg − drtg |
| efg_pct, opp_efg_pct | (FGM + 0.5 × 3PM) ÷ FGA, *fraction* |
| tov_pct, opp_tov_pct | TOV ÷ own possessions, *fraction* |
| oreb_pct | OREB ÷ (OREB + opponent DREB), *fraction* |
| dreb_pct | DREB ÷ (DREB + opponent OREB), *fraction* |
| ft_rate, opp_ft_rate | FTA ÷ FGA |
| ts_pct | PTS ÷ (2 × (FGA + 0.44 × FTA)), *fraction* |
| fg3a_rate | 3PA ÷ FGA |
| ast_rate | AST ÷ FGM (share of made shots assisted) |
| fg2_pct, fg3_pct, ft_pct | shooting percentages, *fraction* |
| won, pts, opp_pts, minutes, utc_date | context |

The first four (eFG%, TOV%, OREB%, FT rate) plus the opponent versions are the "four factors".

## player_advanced (one row per player per game)

| column | formula |
|---|---|
| usg_pct | share of team possessions the player used while on court, *%*: (FGA + 0.44 × FTA + TOV) ÷ ((team FGA + 0.44 × team FTA + team TOV) × share on court) |
| ts_pct, efg_pct | as for teams, *fraction* |
| ast_pct | share of teammates' made shots the player assisted while on court, *%*: AST ÷ (share × team FGM − own FGM) |
| tov_pct | turnovers per 100 used possessions, *%* |
| oreb_pct, dreb_pct | share of available rebounds grabbed while on court, *%* |
| stl_pct | steals per 100 opponent possessions while on court, *%* |
| blk_pct | share of opponent 2-point attempts blocked while on court, *%* |
| pts_per40 | points per 40 minutes |
| usage_poss, team_usage_poss_on | the usage numerator and denominator, kept so that totals can be re-aggregated exactly |

Rates are null for players who didn't play. Single-game rates for players with only a few
minutes are noisy; filter on `minutes` before ranking.

## team_form (one row per team per game, in date order)

For every game, the team's numbers **through that game**:

- `games_to_date`, `wins_to_date`, `wins_last5`
- `<stat>_std`: season to date, computed from summed totals (not an average of game ratings)
- `<stat>_last5`: the same over the team's last 5 games

for `pace, ortg, drtg, net_rtg, efg_pct, opp_efg_pct, tov_pct, opp_tov_pct, oreb_pct, dreb_pct,
ft_rate, opp_ft_rate, ts_pct, fg3a_rate, fg3_pct`.

"To date" follows the calendar, not the round number. When a game is postponed and played
weeks later, `games_to_date` reflects the order games were actually played, so it can differ
from the official standings for that round (that happened for a handful of teams in 2023-24
to 2025-26; none so far in 2026-27). The season continues across phases (regular season,
play-in, playoffs, Final Four).

## player_season (one row per player, team and phase group)

`phase_group` is `RS` (regular season) or `POST` (play-in, playoffs and Final Four). A player
who changed teams mid-season has one row per team. Columns: `games, starts`, totals
(`minutes, pts, fgm, fga, fg3m, fg3a, ftm, fta, reb, ast, tov, pir, plus_minus`), per-game
averages (`*_pg`), and `usg_pct, ts_pct, efg_pct, fg3_pct, ft_pct, tov_pct, pts_per40`
computed from the totals.

For any other slice, such as rounds 1-10 or the last 5 rounds, aggregate `player_advanced` yourself:

```python
from elstats import load
from elstats.advanced import player_totals

pa = load("player_advanced", "E2026")
last5 = player_totals(pa[pa["round"] > pa["round"].max() - 5], by=["team_code", "player_id"])
```

## Clutch stats (`elstats/clutch.py`)

Clutch time is the last 5 minutes of the 4th quarter and all of overtime, while the score is within
5 points. The margin before each play decides whether that play counts. Per player per game, from the
play-by-play: minutes on the court in clutch time (starters plus IN / OUT events, as for the lineups),
points, 2P / 3P / FT made and attempted, offensive and defensive rebounds, assists, steals, turnovers,
blocks, and plus-minus over his clutch minutes. These are not saved as a table; the player stats page
(Clutch view) and the player card ("In the clutch") sum them in the browser. Per game there means per
game he played in clutch time.

## Assisted and unassisted makes (`elstats/assisted.py`)

The play-by-play logs an assist (AS) as its own event, usually right after the made shot. Each AS is
linked to the latest made field goal of the same team, at most 5 seconds of game clock before it, that
has no assist yet; that make is *assisted*. Every other make is *unassisted*: the scorer created the
shot himself. An AS with no make to link to is an assist on a shooting foul and changes no make.
In 2025-26 and 2026-27 about 87-88% of assists link to a field goal, 10-11% go with free throws and about 2% find nothing.

Per player per game: assisted 2-pointers and 3-pointers made (`a2m`, `a3m`). Not saved as a table; the
player stats page (Creation view: UNAST, UNAST%, AST'D 2PM%, AST'D 3PM%) and the player card's
percentile ranks ("Unassisted %") sum them in the browser.

## On/off swing (`elstats/onoff.py`)

Built on the lineup stints (`elstats/lineups.py`). Per player per game: the points his team scored and
allowed and the possessions played while he was on the court; per team per game the same for the whole
game. Possessions are the average of the two sides' counts in each stint. Summed over the selected
games (only games he played), *off* = whole game − on, and

- ON NET = 100 × (points on − allowed on) ÷ possessions on; OFF NET the same with him on the bench
- SWING = ON NET − OFF NET: how much better his team does with him on the court

Not saved as a table; the player stats page (Advanced view: ON NET, OFF NET, ON/OFF; and the "On/off swing" leaders) sums them in
the browser. The table needs 25+ bench possessions for OFF NET; the swing leaders need 150+ possessions
on the court and 75+ on the bench. On/off mixes a player's own effect with who he plays with and
against, and small samples swing a lot.

## Win shares (`elstats/winshares.py`)

Basketball-Reference's win shares with EuroLeague league averages (points per possession, points per
game and pace over the season), worked out per player per game so they can be summed over any games:

- marginal offense = points produced − 0.92 × league PPP × offensive possessions (Dean Oliver's points
  produced and possessions, using the team's totals in that game)
- marginal defense = (MIN ÷ team MIN) × team defensive possessions × (1.08 × league PPP − DRtg ÷ 100),
  with Oliver's individual defensive rating (stops from steals, blocks, defensive rebounds and a minutes
  share of forced misses, turnovers and free throws, against the team's defensive rating in that game)
- marginal points per win = 0.32 × league points per game × (team pace ÷ league pace)
- OWS and DWS = marginal offense / defense ÷ marginal points per win; WS = OWS + DWS; WS/40 per 40 minutes

A team's win shares add up to about its wins: in 2025-26 the 20 teams' totals correlate 0.97 with
their wins and sum to 94% of them. League average WS/40 is about 0.090. Not saved as a table; the
player stats page (Advanced view: WS, WS/40; "Win shares" leaders) sums them in the browser.

## RAPM (`elstats/rapm.py`)

Regularized adjusted plus-minus, from the lineup stints (`elstats/lineups.py`, which now numbers each
stint so both teams' rows can be paired). Each stint gives two observations, one per team on offense:
its points per 100 possessions (possessions = average of the two sides' counts), weighted by the
possessions. A ridge regression explains them as

    100 × pts ÷ poss ≈ league average + Σ O of the five on offense − Σ D of the five on defense

with a penalty λ × (Σ O² + Σ D²) that pulls every player toward 0 until the data says otherwise. λ is
chosen per season by 5-fold cross-validation over games (2000 for 2026-27 so far, 5000 for 2025-26).
O-RAPM = O, D-RAPM = D (points saved per 100 possessions; higher is better), RAPM = O-RAPM + D-RAPM.
Fit on every game of the season, all phases. Not saved as a table: the player stats page (Advanced view,
RAPM leaders) shows it; the game filters change who is listed, not the numbers. Early in a season the
estimates are noisy and small: read them as a ranking more than as exact points.

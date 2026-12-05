# Data dictionary

All tables live in `data/processed/<season>/<table>.parquet` (one file per season)
and load with `elstats.load("<table>", seasons=...)`. Season codes are `E<start year>`,
so `E2026` is the 2026-27 season.

Every game-level table carries `season`, `game_code`, `phase` and `round`, so any table
can be filtered to a single gameday with `df[(df.phase == "RS") & (df["round"] == 14)]`.

`phase` values: `RS` regular season, `PI` play-in, `PO` playoffs, `FF` Final Four.
Team codes (`IST`, `PAR`, `OLY` ...) are the API's three-letter club codes; player ids look
like `P007200` and are stable across seasons.

## games
One row per scheduled game (played or not). Source: `api-live.euroleague.net/v2 .../games`.

| column | meaning |
|---|---|
| game_code | game number within the season (join key for every other table) |
| game_id | API identifier, e.g. `E2026_12` |
| phase, phase_name | competition phase (see above) |
| round, round_name | round number within the phase (gameday) |
| played | game finished |
| game_status | API status text |
| utc_date, local_date | tip-off time in UTC and in local venue time |
| home_code, home_name, away_code, away_name | teams |
| home_score, away_score | final score (null until played) |
| home_q1..q4, away_q1..q4 | points per quarter |
| home_ot, away_ot, ot_periods | overtime points and number of OT periods |
| winner_code | winning team |
| venue_code, venue_name, is_neutral_venue | arena (Final Four is neutral) |
| attendance | spectators |
| referees | comma-separated referee names |

## team_boxscores
Two rows per played game (one per team). Source: `live.euroleague.net/api/Boxscore`.

| column | meaning |
|---|---|
| team_code, team_name, opp_code, is_home, coach | |
| minutes | team minutes (200 in regulation, +25 per OT) |
| pts, opp_pts, won | |
| fg2m/fg2a, fg3m/fg3a, ftm/fta | made/attempted 2s, 3s, free throws |
| oreb, dreb, reb | rebounds (include team rebounds) |
| ast, stl, tov, blk, blk_against | |
| pf, fouls_drawn | fouls committed / received |
| pir | Performance Index Rating (EuroLeague "valuation") |
| team_oreb, team_dreb, team_tov | team (non-player) rebounds and turnovers, already included above |
| pts_q1..pts_q4, pts_ot | points per quarter and in overtime |

## player_boxscores
One row per player listed in a game's box score. Same stat columns as `team_boxscores`, plus:

| column | meaning |
|---|---|
| player_id, player_name, dorsal | id, "LAST, FIRST" name, jersey number |
| is_starter | in the starting five |
| minutes | minutes played as a decimal (33:21 -> 33.35); null if did not play |
| did_play | minutes recorded |
| plus_minus | on-court point differential |

## play_by_play
Every logged event. Source: `live.euroleague.net/api/PlayByPlay`.

Rows are in game order. That is mostly the feed's entry order (`event_num`), but scorers sometimes
enter a missed play minutes later; those late entries are moved back to their clock position.
Final `home_score`/`away_score` match the official result in every game. In about 200 of ~150k
scoring events the feed's running score jumps by a different amount than the play is worth
(scorer corrections), so count points from `play_type` / `shots`, not from score differences.

| column | meaning |
|---|---|
| event_num | feed's entry sequence number within the game (join key to `shots.event_num`) |
| period | 1-4 quarters, 5+ overtimes |
| minute | game minute (1-40, 41+ in OT) |
| clock | time left in the period, `MM:SS` |
| seconds_elapsed | seconds since tip-off (the feed's clock can jitter by a second or two) |
| play_type | event code (see below) |
| play_info | readable description, e.g. `Assist (1)` |
| team_code, player_id, player_name, dorsal | who did it (blank for game events) |
| home_score, away_score | running score after the event |
| comment | free text from the scorer, rarely used |

Common `play_type` codes: `2FGM/2FGA`, `3FGM/3FGA`, `FTM/FTA` made/missed shots; `O/D` offensive/defensive
rebound; `AS` assist; `TO` turnover; `ST` steal; `FV` block; `AG` shot blocked; `CM` foul; `RV` foul drawn;
`OF` offensive foul; `CMU/CMT/CMD` unsportsmanlike/technical/disqualifying foul; `IN/OUT` substitution;
`TOUT` timeout; `TOUT_TV` TV timeout; `BP/EP` begin/end period; `JB` jump ball; `EG` end of game.

## shots
Every shot and free throw with court coordinates. Source: `live.euroleague.net/api/Points`.

| column | meaning |
|---|---|
| event_num | matches `play_by_play.event_num` |
| team_code, is_home, player_id, player_name | |
| action_id, action | raw code (`2FGM`, `3FGA`, `FTM`, `LAYUPMD`, `DUNK` ...) and description |
| shot_type | `2PT`, `3PT` or `FT` |
| made, points | |
| coord_x, coord_y | location in centimetres relative to the basket (x across the court, y towards half court; the 3-point line is ~675). Null for free throws |
| zone | court zone letter from the feed |
| fastbreak, second_chance, points_off_turnover | shot context flags |
| minute, clock, utc | timing |
| score_a, score_b | running score in feed order (team A is listed first in the play-by-play) |

## standings
Regular-season table after each round. Source: `api-live.euroleague.net/v3 .../rounds/<n>/basicstandings`.

| column | meaning |
|---|---|
| round | standings after this round |
| position, position_change | rank and movement vs. previous round |
| team_code, team_name | |
| games_played, wins, losses, win_pct | |
| points_for, points_against, point_diff | |
| home_record, away_record, last10_record | `W-L` strings |
| last5_form | e.g. `WWLWW`, oldest first |
| group | standings group (Regular Season) |

## people

One row per player registered with a club in the season (from the v2 `people` feed, players only).
A player who changed clubs keeps his latest spell. Used for positions on the player card.

| column | meaning |
|---|---|
| `player_id` | same id as in `player_boxscores` (`P` + person code) |
| `player_name` | `SURNAME, NAME` |
| `position` | Guard, Forward or Center |
| `height_cm` | height in centimetres (missing when the feed has 0) |
| `birth_date` | date of birth |
| `country` | nationality |
| `club_code`, `dorsal`, `active` | latest club, shirt number, whether he is still on the roster |

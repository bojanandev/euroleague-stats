// Player stats page: aggregates the per-game rows and draws the table and charts.
// Data comes from data/players.js (window.EL_PLAYER_DATA), written by elstats/players.py.
(function () {
  'use strict';
  // the player stats page and team pages load the season's shared data file (data/players.js) first
  const D = window.EL_PLAYER_DATA;
  window.EL_PLAYER_DATA = D;  // shared with the player card (assets/playercard.js)
  // clutch numbers (last 5 minutes of the 4th quarter or overtime, score within 5) come sparse:
  // add them to every row, zeros where the game had no clutch time
  if (D.clutch && !D.clutchMerged) {
    const n = D.clutch.cols.length, at = D.cols.length;
    D.cols = D.cols.concat(D.clutch.cols);
    D.rows.forEach(function (r) { for (let k = 0; k < n; k++) r.push(0); });
    // a sparse row is [row index, *values without cgame], or [row index] for a player who sat out the clutch time
    D.clutch.rows.forEach(function (c) { const r = D.rows[c[0]]; r[at] = 1; for (let k = 1; k < c.length; k++) r[at + k] = c[k]; });
    D.clutchMerged = true;
  }
  // a team page fixes the team (<main data-team="CODE">); its Team filter stays hidden
  const FIXED = (document.querySelector('main[data-team]') || { dataset: {} }).dataset.team;
  const C = {};
  D.cols.forEach(function (c, i) { C[c] = i; });
  const SUM = D.cols.slice(C.min);
  // RAPM, fit on the whole season: player index -> [O-RAPM, D-RAPM, RAPM, on-court possessions]
  const RAPM = {};
  ((D.rapm || {}).rows || []).forEach(function (r) { RAPM[r[0]] = r.slice(1); });
  const HAS_RAPM = !!(D.rapm && D.rapm.rows && D.rapm.rows.length);
  const rp = function (S, i) { const r = RAPM[S.p]; return r ? r[i] : NaN; };
  // on/off: each team's whole game [game, team, points, allowed, possessions], keyed by game and team
  const ON = C.oposs !== undefined && D.teamgames;
  const TG = {};
  (D.teamgames || []).forEach(function (t) { TG[t[0] * 1000 + t[1]] = t; });
  const NS = 'http://www.w3.org/2000/svg';
  const $ = function (id) { return document.getElementById(id); };
  const tshort = function (i) { return D.teams[i][1]; };
  const PAGE = 50;
  const state = { phase: D.phases.findIndex(function (p) { return p[0] === 'RS'; }), team: -1, split: 'all',
    games: null, mins: 10, q: '', view: 'basic', unit: 'game', sort: null, desc: true, shown: PAGE, stat: 'pts', n: 20 };

  // ---------------------------------------------------------------- aggregation
  function filtered() {
    let rows = D.rows.filter(function (r) {
      return (state.phase < 0 || r[C.phase] === state.phase) && (state.team < 0 || r[C.t] === state.team);
    });
    const s = state.split;
    if (s === 'home') rows = rows.filter(function (r) { return r[C.home] === 1; });
    if (s === 'away') rows = rows.filter(function (r) { return r[C.home] === 0; });
    if (s === 'won') rows = rows.filter(function (r) { return r[C.won] === 1; });
    if (s === 'lost') rows = rows.filter(function (r) { return r[C.won] === 0; });
    if (s === 'last5' || s === 'last10') {
      const n = s === 'last5' ? 5 : 10, by = {};
      rows.forEach(function (r) { (by[r[C.p]] = by[r[C.p]] || []).push(r); });  // rows are in date order
      rows = [];
      Object.keys(by).forEach(function (p) { rows = rows.concat(by[p].slice(-n)); });
    }
    return rows;
  }
  function aggregate(rows) {
    const by = {};
    rows.forEach(function (r) {
      let S = by[r[C.p]];
      if (!S) {
        S = by[r[C.p]] = { p: r[C.p], g: 0, gs: 0, cgp: 0, cw: 0, tpts: 0, topp: 0, tposs: 0, teams: [] };
        SUM.forEach(function (k) { S[k] = 0; });
      }
      S.g += 1; S.gs += r[C.start];
      if (C.cmin !== undefined && r[C.cmin] > 0) { S.cgp += 1; S.cw += r[C.won]; }  // played in clutch time
      if (S.teams.indexOf(r[C.t]) < 0) S.teams.push(r[C.t]);
      SUM.forEach(function (k) { S[k] += r[C[k]]; });
      const tg = ON && TG[r[C.g] * 1000 + r[C.t]];
      if (tg) { S.tpts += tg[2]; S.topp += tg[3]; S.tposs += tg[4]; }
    });
    return Object.keys(by).map(function (k) { return by[k]; });
  }
  function qualifies(S) {
    const minGames = state.games === null ? defaultGames() : state.games;
    return S.g >= minGames && S.min / S.g >= state.mins;
  }
  const CLUTCH_GAMES = FIXED ? 1 : 3;  // fewest clutch games for the clutch table and leaders
  const clutchOk = function (S) { return S.cgp >= CLUTCH_GAMES; };
  let maxGames = 0;
  function defaultGames() { return Math.ceil(maxGames * 0.4); }  // regular contributors by default
  const div = function (a, b) { return b ? a / b : NaN; };
  const OFF_MIN = 25;                       // fewest bench possessions for an off rating in the table
  const SWING_ON = 150, SWING_OFF = 75;     // and for the swing leaders: on and off possessions
  function x(S, k) {
    switch (k) {
      case 'reb': return S.oreb + S.dreb;
      case 'fgm': return S.fg2m + S.fg3m;
      case 'fga': return S.fg2a + S.fg3a;
      case 'creb': return S.coreb + S.cdreb;
      case 'cfgm': return S.cfg2m + S.cfg3m;
      case 'cfga': return S.cfg2a + S.cfg3a;
      case 'afgm': return S.a2m + S.a3m;                        // assisted makes
      case 'u2m': return S.fg2m - S.a2m;                        // unassisted makes
      case 'u3m': return S.fg3m - S.a3m;
      case 'ufgm': return S.fg2m + S.fg3m - S.a2m - S.a3m;
      case 'ws': return S.ows + S.dws;
      default: return S[k];
    }
  }
  const M = {
    fg2p: function (S) { return 100 * div(S.fg2m, S.fg2a); },
    fg3p: function (S) { return 100 * div(S.fg3m, S.fg3a); },
    ftp: function (S) { return 100 * div(S.ftm, S.fta); },
    fgp: function (S) { return 100 * div(x(S, 'fgm'), x(S, 'fga')); },
    efg: function (S) { return 100 * div(x(S, 'fgm') + 0.5 * S.fg3m, x(S, 'fga')); },
    ts: function (S) { return 100 * div(S.pts, 2 * (x(S, 'fga') + 0.44 * S.fta)); },
    usg: function (S) { return 100 * div(S.upos, S.tupos); },
    fg3ar: function (S) { return 100 * div(S.fg3a, x(S, 'fga')); },
    ftr: function (S) { return 100 * div(S.fta, x(S, 'fga')); },
    asttov: function (S) { return div(S.ast, S.tov); },
    pts40: function (S) { return 40 * div(S.pts, S.min); },
    pir40: function (S) { return 40 * div(S.pir, S.min); },
    reb40: function (S) { return 40 * div(x(S, 'oreb') + S.dreb, S.min); },
    ast40: function (S) { return 40 * div(S.ast, S.min); },
    cfgp: function (S) { return 100 * div(x(S, 'cfgm'), x(S, 'cfga')); },
    cfg3p: function (S) { return 100 * div(S.cfg3m, S.cfg3a); },
    cftp: function (S) { return 100 * div(S.cftm, S.cfta); },
    cts: function (S) { return 100 * div(S.cpts, 2 * (x(S, 'cfga') + 0.44 * S.cfta)); },
    cwp: function (S) { return 100 * div(S.cw, S.cgp); },
    ufgp: function (S) { return 100 * div(x(S, 'ufgm'), x(S, 'fgm')); },   // share of his makes that were unassisted
    a2p: function (S) { return 100 * div(S.a2m, S.fg2m); },                // share of 2PM / 3PM that were assisted
    a3p: function (S) { return 100 * div(S.a3m, S.fg3m); },
    // on/off, per 100 possessions; the off side needs OFF_MIN possessions to say anything
    onortg: function (S) { return 100 * div(S.opts, S.oposs); },
    ondrtg: function (S) { return 100 * div(S.oopp, S.oposs); },
    onnet: function (S) { return 100 * div(S.opts - S.oopp, S.oposs); },
    offposs: function (S) { return S.tposs - S.oposs; },
    offnet: function (S) { const p = S.tposs - S.oposs; return p < OFF_MIN ? NaN : 100 * div(S.tpts - S.opts - (S.topp - S.oopp), p); },
    swing: function (S) { return M.onnet(S) - M.offnet(S); },
    ws40: function (S) { return 40 * div(S.ows + S.dws, S.min); },
    orapm: function (S) { return rp(S, 0); },
    drapm: function (S) { return rp(S, 1); },
    rapm: function (S) { return rp(S, 2); },
    rposs: function (S) { return rp(S, 3); },
  };

  // ---------------------------------------------------------------- formatting
  function f1(v, d) { return isNaN(v) ? '–' : v.toFixed(d === undefined ? 1 : d).replace('-', '−'); }
  function clock(m) { if (isNaN(m)) return '–'; const s = Math.round(m * 60); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }

  // ---------------------------------------------------------------- table
  // [key, label, kind, title]; kind: count follows the unit, rate/pct are fixed
  const COMMON = [['g', 'GP', 'int', 'Games played'], ['gs', 'GS', 'int', 'Games started'], ['min', 'MIN', 'min', 'Minutes']];
  const VIEWS = {
    basic: COMMON.concat([['pts', 'PTS', 'count'], ['reb', 'REB', 'count'], ['oreb', 'OREB', 'count'],
      ['dreb', 'DREB', 'count'], ['ast', 'AST', 'count'], ['stl', 'STL', 'count'], ['blk', 'BLK', 'count'],
      ['tov', 'TOV', 'count'], ['pf', 'PF', 'count', 'Fouls committed'], ['fd', 'FD', 'count', 'Fouls drawn'],
      ['pir', 'PIR', 'count', 'Performance index rating'], ['pm', '+/−', 'signed', 'Plus-minus']]),
    shooting: COMMON.concat([['fgm', 'FGM', 'count'], ['fga', 'FGA', 'count'], ['fgp', 'FG%', 'pct'],
      ['fg2m', '2PM', 'count'], ['fg2a', '2PA', 'count'], ['fg2p', '2P%', 'pct'],
      ['fg3m', '3PM', 'count'], ['fg3a', '3PA', 'count'], ['fg3p', '3P%', 'pct'],
      ['ftm', 'FTM', 'count'], ['fta', 'FTA', 'count'], ['ftp', 'FT%', 'pct'],
      ['efg', 'eFG%', 'pct'], ['ts', 'TS%', 'pct']]),
    advanced: COMMON.concat([['usg', 'USG%', 'pct', 'Share of team possessions used while on court'],
      ['ts', 'TS%', 'pct'], ['efg', 'eFG%', 'pct'], ['fg3ar', '3PA RATE', 'pct', 'Share of shots from three, %'],
      ['ftr', 'FT RATE', 'pct', 'FTA per 100 FGA'], ['asttov', 'AST/TOV', 'ratio'],
      ['pts40', 'PTS/40', 'rate', 'Points per 40 minutes'], ['reb40', 'REB/40', 'rate'], ['ast40', 'AST/40', 'rate'],
      ['pir40', 'PIR/40', 'rate', 'PIR per 40 minutes']]),
    // clutch: per game means per game he played in clutch time, per 40 means per 40 clutch minutes
    clutch: [['cgp', 'GP', 'int', 'Games he played in clutch time'], ['cwp', 'W–L', 'rec', 'His team\u2019s record in those games'],
      ['cmin', 'MIN', 'cmin', 'Clutch minutes'], ['cpts', 'PTS', 'ccount'], ['cfgm', 'FGM', 'ccount'], ['cfga', 'FGA', 'ccount'],
      ['cfgp', 'FG%', 'pct'], ['cfg3m', '3PM', 'ccount'], ['cfg3a', '3PA', 'ccount'], ['cfg3p', '3P%', 'pct'],
      ['cftm', 'FTM', 'ccount'], ['cfta', 'FTA', 'ccount'], ['cftp', 'FT%', 'pct'], ['cts', 'TS%', 'pct'],
      ['creb', 'REB', 'ccount'], ['cast', 'AST', 'ccount'], ['cstl', 'STL', 'ccount'], ['ctov', 'TOV', 'ccount'],
      ['cblk', 'BLK', 'ccount'], ['cpm', '+/−', 'csigned', 'Plus-minus in clutch time']],
  };
  if (C.cmin === undefined) delete VIEWS.clutch;
  // creation: who makes his own shot. Assisted = a teammate's assist was logged on the make
  VIEWS.creation = COMMON.concat([['fgm', 'FGM', 'count'], ['afgm', 'AST\u2019D', 'count', 'Assisted field goals made'],
    ['ufgm', 'UNAST', 'count', 'Unassisted field goals made: he created the shot himself'],
    ['ufgp', 'UNAST%', 'pct', 'Share of his field goals made that were unassisted'],
    ['fg2m', '2PM', 'count'], ['u2m', 'UNAST 2PM', 'count', 'Unassisted 2-pointers made'], ['a2p', 'AST\u2019D 2PM%', 'pct', 'Share of his 2-pointers made that were assisted'],
    ['fg3m', '3PM', 'count'], ['u3m', 'UNAST 3PM', 'count', 'Unassisted 3-pointers made'], ['a3p', 'AST\u2019D 3PM%', 'pct', 'Share of his 3-pointers made that were assisted'],
    ['ast', 'AST', 'count', 'Assists he gave']]);
  if (C.a2m === undefined) delete VIEWS.creation;
  // on/off: the team's net rating with him on the court and on the bench, over the selected games
  VIEWS.onoff = COMMON.concat([['oposs', 'ON POSS', 'poss', 'Possessions played with him on the court'],
    ['onortg', 'ON ORTG', 'rate', 'Team points scored per 100 possessions with him on the court'],
    ['ondrtg', 'ON DRTG', 'rate', 'Team points allowed per 100 possessions with him on the court'],
    ['onnet', 'ON NET', 'nsigned', 'Team net rating with him on the court'],
    ['offposs', 'OFF POSS', 'poss', 'Possessions his team played with him on the bench (in the games he played)'],
    ['offnet', 'OFF NET', 'nsigned', 'Team net rating with him on the bench, in the games he played'],
    ['swing', 'SWING', 'nsigned', 'On/off swing: ON NET − OFF NET. How much better his team is with him on the court']]);
  if (!ON) delete VIEWS.onoff;
  // value: win shares, the wins he produced (Basketball-Reference's method, game by game)
  VIEWS.value = COMMON.concat([['ows', 'OWS', 'ws', 'Offensive win shares'], ['dws', 'DWS', 'ws', 'Defensive win shares'],
    ['ws', 'WS', 'ws', 'Win shares: wins he produced, offense plus defense'],
    ['ws40', 'WS/40', 'ws40', 'Win shares per 40 minutes; 0.090 is about average'],
    ['pts', 'PTS', 'count'], ['pir', 'PIR', 'count', 'Performance index rating']]);
  if (C.ows === undefined) delete VIEWS.value;
  // impact: RAPM, per 100 possessions, fit on every stint of the season (the game filters don't change it)
  VIEWS.impact = COMMON.concat([['rposs', 'POSS', 'poss', 'Possessions he played this season (all games), the RAPM sample'],
    ['orapm', 'O-RAPM', 'nsigned', 'Points per 100 possessions he adds on offense, adjusted for teammates and opponents'],
    ['drapm', 'D-RAPM', 'nsigned', 'Points per 100 possessions he saves on defense, adjusted for teammates and opponents'],
    ['rapm', 'RAPM', 'nsigned', 'O-RAPM + D-RAPM: his effect on the scoring margin per 100 possessions'],
    ['pm', '+/−', 'signed', 'Raw plus-minus, for comparison']]);
  if (!HAS_RAPM) delete VIEWS.impact;
  function value(S, col) {  // number used for sorting and display
    const k = col[0], kind = col[2];
    if (kind === 'int') return S[k];
    if (kind === 'poss') return M[k] ? M[k](S) : S[k];
    if (M[k]) return M[k](S);
    if (kind === 'cmin') return state.unit === 'total' ? S.cmin : div(S.cmin, S.cgp);
    if (kind === 'ccount' || kind === 'csigned') {
      const c = x(S, k);
      if (state.unit === 'total') return c;
      if (state.unit === 'per40') return 40 * div(c, S.cmin);
      return div(c, S.cgp);
    }
    if (k === 'min') return state.unit === 'total' ? S.min : div(S.min, S.g);
    const v = x(S, k);
    if (state.unit === 'total') return v;
    if (state.unit === 'per40') return 40 * div(v, S.min);
    return div(v, S.g);
  }
  function text(S, col) {
    const v = value(S, col), kind = col[2];
    if (kind === 'int') return String(v);
    if (kind === 'poss') return f1(v, 0);
    if (kind === 'rec') return S.cw + '–' + (S.cgp - S.cw);
    if (kind === 'cmin') return state.unit === 'total' ? f1(v, 0) : clock(v);
    if (col[0] === 'min') return state.unit === 'total' ? f1(v, 0) : clock(v);
    if (kind === 'ratio') return f1(v, 2);
    if (kind === 'ws') return f1(v, state.unit === 'game' ? 3 : 2);
    if (kind === 'ws40') return f1(v, 3);
    const d = state.unit === 'total' && /^c?(count|signed)$/.test(kind) ? 0 : 1;
    const t = f1(v, d);
    return /signed$/.test(kind) && v > 0 ? '+' + t : t;
  }
  function matches(S) {
    if (!state.q) return true;
    const n = D.players[S.p].toLowerCase();
    return state.q.split(/\s+/).every(function (w) { return n.indexOf(w) >= 0; });
  }
  let lastCsv = null;
  function renderTable(list) {
    if (state.view === 'clutch') list = list.filter(clutchOk);
    const cols = VIEWS[state.view];
    if (!state.sort || !cols.some(function (c) { return c[0] === state.sort; })) {
      state.sort = { basic: 'pts', shooting: 'fgm', advanced: 'usg', clutch: 'cpts', creation: 'ufgm', onoff: 'swing', value: 'ws', impact: 'rapm' }[state.view];
      state.desc = true;
    }
    const sc = cols.find(function (c) { return c[0] === state.sort; });
    const val = function (S) { const v = value(S, sc); return isNaN(v) ? -Infinity : v; };
    list = list.slice().sort(function (a, b) { return (state.desc ? val(b) - val(a) : val(a) - val(b)) || a.p - b.p; });
    const t = $('player-table');
    t.textContent = '';
    const head = t.createTHead().insertRow();
    ['#', 'Player', 'Team'].forEach(function (h, i) {
      const th = document.createElement('th'); th.textContent = h; if (!i) th.className = 'num'; head.appendChild(th);
    });
    cols.forEach(function (c) {
      const th = document.createElement('th');
      th.textContent = c[1]; th.className = 'num'; th.scope = 'col'; th.tabIndex = 0;
      if (c[3]) th.title = c[3];
      if (c[0] === state.sort) th.setAttribute('aria-sort', state.desc ? 'descending' : 'ascending');
      const go = function () {
        if (state.sort === c[0]) state.desc = !state.desc;
        else { state.sort = c[0]; state.desc = !/^c?(tov|pf)$/.test(c[0]); }
        render();
      };
      th.addEventListener('click', go);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      head.appendChild(th);
    });
    const body = t.createTBody();
    const csv = [['Player', 'Team'].concat(cols.map(function (c) { return c[1]; }))];
    list.forEach(function (S, i) {
      const team = S.teams.map(tshort).join(' / ');
      const line = [D.players[S.p], team].concat(cols.map(function (c) { return text(S, c); }));
      csv.push(line);
      if (i >= state.shown) return;
      const tr = body.insertRow();
      const n = tr.insertCell(); n.textContent = i + 1; n.className = 'num muted';
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'plink'; b.dataset.p = S.p; b.textContent = D.players[S.p];
      b.title = 'Open ' + D.players[S.p] + '\u2019s player card';
      tr.insertCell().appendChild(b);
      tr.insertCell().textContent = team;
      cols.forEach(function (c) { const td = tr.insertCell(); td.className = 'num'; td.textContent = text(S, c); });
    });
    lastCsv = csv;
    $('more').hidden = list.length <= state.shown;
    $('more').textContent = 'Show more (' + (list.length - state.shown) + ' more)';
    const unitTxt = { game: 'per game', total: 'totals', per40: 'per 40 minutes' }[state.unit];
    const minGames = state.games === null ? defaultGames() : state.games;
    if (state.view === 'clutch') {
      $('table-note').textContent = list.length + (list.length === 1 ? ' player' : ' players') + ' with at least ' + minGames + ' games, ' + state.mins +
        ' minutes per game and ' + CLUTCH_GAMES + (CLUTCH_GAMES === 1 ? ' game' : ' games') + ' in clutch time, ' +
        { game: 'per clutch game', total: 'totals', per40: 'per 40 clutch minutes' }[state.unit] +
        '. Clutch time: the last 5 minutes of the 4th quarter and overtime with the score within 5. Click a column to sort.';
      return;
    }
    if (state.view === 'impact') {
      $('table-note').textContent = list.length + (list.length === 1 ? ' player' : ' players') + ' with at least ' + minGames + ' games and ' + state.mins +
        ' minutes per game. RAPM is per 100 possessions and fit on every game of the ' + D.label + ' season (λ = ' + D.rapm.lambda +
        '), so the game filters change who is listed, not the numbers; +/− follows the unit. Click a column to sort.';
      return;
    }
    const flat = state.view === 'advanced' || state.view === 'onoff';
    $('table-note').textContent = list.length + (list.length === 1 ? ' player' : ' players') + ' with at least ' + minGames + ' games and ' + state.mins +
      ' minutes per game' + (flat ? '' : ', ' + unitTxt) + '. ' + (state.view === 'onoff' ? 'Ratings are per 100 possessions over the games he ' +
      'played; OFF NET needs ' + OFF_MIN + '+ bench possessions. ' : '') + 'Click a column to sort.';
  }

  // ---------------------------------------------------------------- charts
  const LEAD = [['pts', 'Points', 'count'], ['reb', 'Rebounds', 'count'], ['ast', 'Assists', 'count'],
    ['stl', 'Steals', 'count'], ['blk', 'Blocks', 'count'], ['pir', 'PIR', 'count'], ['fg3m', '3-pointers made', 'count'],
    ['oreb', 'Offensive rebounds', 'count'], ['fd', 'Fouls drawn', 'count'], ['pm', 'Plus-minus', 'signed'],
    ['ts', 'TS%', 'pct'], ['efg', 'eFG%', 'pct'], ['fg3p', '3P%', 'pct'], ['ftp', 'FT%', 'pct'],
    ['usg', 'USG%', 'pct'], ['asttov', 'Assist to turnover ratio', 'ratio'], ['pts40', 'Points per 40 minutes', 'rate'],
    ['pir40', 'PIR per 40 minutes', 'rate']].concat(C.a2m === undefined ? [] : [
    ['ufgm', 'Unassisted field goals', 'count'], ['ufgp', 'Share of makes unassisted', 'pct']]).concat(ON ? [['swing', 'On/off swing (net rating)', 'nsigned'], ['onnet', 'On-court net rating', 'nsigned']] : []).concat(C.ows === undefined ? [] : [['ws', 'Win shares', 'ws'],
    ['ws40', 'Win shares per 40 minutes', 'ws40']]).concat(HAS_RAPM ? [['rapm', 'RAPM (whole season)', 'nsigned'],
    ['orapm', 'Offensive RAPM (whole season)', 'nsigned'], ['drapm', 'Defensive RAPM (whole season)', 'nsigned']] : []).concat(C.cmin === undefined ? [] : [
    ['cpts', 'Clutch points', 'ccount'], ['cpm', 'Clutch plus-minus', 'csigned'], ['cts', 'Clutch TS%', 'pct'],
    ['cwp', 'Team win % in his clutch games', 'pct']]);
  // shooting leaders need volume: [attempt stat, per game, label]
  const VOLUME = { ts: ['fga', 3, 'FGA'], efg: ['fga', 3, 'FGA'], fg3p: ['fg3a', 2, '3PA'], ftp: ['fta', 1.5, 'FTA'],
    usg: ['fga', 1, 'FGA'], ufgp: ['fgm', 2, 'FGM'] };
  function el(tag, attrs, txt) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (txt !== undefined) e.textContent = txt;
    return e;
  }
  function ticks(lo, hi, n) {
    const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    const step = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).find(function (s) { return s >= raw; }) || raw;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-3; v += step) out.push(+v.toFixed(6));
    return out;
  }
  function frame(parent, svg) {
    parent.textContent = '';
    const w = document.createElement('div'); w.className = 'chart-wrap'; w.appendChild(svg); parent.appendChild(w);
  }
  function unitLabel(kind) {
    if (!/^(c?(count|signed)|ws)$/.test(kind)) return '';
    return { game: ' per game', total: ' (totals)', per40: ' per 40 minutes' }[state.unit];
  }
  function renderLeaders(list) {
    const L = LEAD.find(function (l) { return l[0] === state.stat; });
    const col = [L[0], L[1], L[2]];
    const need = VOLUME[L[0]];
    if (need) list = list.filter(function (S) { return x(S, need[0]) >= need[1] * S.g; });
    const isClutch = /^c(pts|pm|ts|wp)$/.test(L[0]);
    if (isClutch) list = list.filter(clutchOk);
    if (L[0] === 'cts') list = list.filter(function (S) { return x(S, 'cfga') + S.cfta >= 10; });
    const isRapm = /rapm$/.test(L[0]);
    const isOnOff = L[0] === 'swing' || L[0] === 'onnet';
    if (isOnOff) list = list.filter(function (S) { return S.oposs >= SWING_ON && (L[0] === 'onnet' || M.offposs(S) >= SWING_OFF); });
    const pts = list.map(function (S) { return { S: S, v: value(S, col) }; }).filter(function (q) { return !isNaN(q.v); })
      .sort(function (a, b) { return b.v - a.v; });
    const avg = pts.length ? pts.reduce(function (a, q) { return a + q.v; }, 0) / pts.length : 0;
    const top = pts.slice(0, state.n);
    $('c-title').textContent = L[1] + unitLabel(L[2]) + ': top ' + top.length;
    $('c-caption').textContent = (need ? 'Players with at least ' + need[1] + ' ' + need[2] + ' per game. ' : '') +
      (isClutch ? 'Players with ' + CLUTCH_GAMES + '+ games in clutch time' + (L[0] === 'cts' ? ' and 10+ clutch shots (FGA + FTA)' : '') +
        '; per game means per clutch game. ' : '') + (isOnOff ? 'Players with ' + SWING_ON + '+ possessions on the court' +
        (L[0] === 'swing' ? ' and ' + SWING_OFF + '+ on the bench' : '') + ', per 100 possessions. ' : '') + (isRapm ? 'Per 100 possessions, fit on the whole season (it does not follow the ' +
        'game filters). ' : '') + 'Bars start at zero. The dashed line is the average of all ' + pts.length +
      ' players who pass the filters. Hover or tap a bar for details.';
    if (!top.length) { $('leaders').textContent = 'No players pass the filters.'; return; }
    const d = L[2] === 'ratio' ? 2 : L[2] === 'ws40' ? 3 : L[2] === 'ws' ? (state.unit === 'game' ? 3 : 2) :
      /^c?(count|signed)$/.test(L[2]) && state.unit === 'total' ? 0 : 1;
    const rowH = 24, ml = 210, mr = 56, mt = 8, mb = 30, w = 720, h = mt + mb + rowH * top.length;
    const lo = Math.min(0, top[top.length - 1].v, avg), hi = Math.max(top[0].v, avg, 0) || 1;
    const sx = function (v) { return ml + (v - lo) / (hi - lo) * (w - ml - mr); };
    const s = el('svg', { class: 'chart', viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': L[1] + ' leaders' });
    ticks(lo, hi, 6).forEach(function (t) {
      s.appendChild(el('line', { class: 'grid', x1: sx(t), x2: sx(t), y1: mt, y2: h - mb }));
      s.appendChild(el('text', { class: 'tick', x: sx(t), y: h - mb + 16, 'text-anchor': 'middle' }, String(t)));
    });
    top.forEach(function (q, i) {
      const y = mt + rowH * (i + 0.5);
      const g = el('g', { class: 'mark row plink-svg', tabindex: '0', 'data-p': q.S.p, 'data-tip': D.players[q.S.p] + ' (' + q.S.teams.map(tshort).join(' / ') +
        '): ' + f1(q.v, d) + ' · ' + (isClutch ? q.S.cgp + ' clutch games, ' + clock(q.S.cmin / q.S.cgp) + ' clutch minutes per game, team ' +
        q.S.cw + '–' + (q.S.cgp - q.S.cw) : isRapm ? 'O ' + f1(M.orapm(q.S)) + ', D ' + f1(M.drapm(q.S)) + ', ' + f1(M.rposs(q.S), 0) +
        ' possessions this season' : isOnOff ? 'on ' + (M.onnet(q.S) > 0 ? '+' : '') + f1(M.onnet(q.S)) + ' in ' + f1(q.S.oposs, 0) +
        ' poss., off ' + (M.offnet(q.S) > 0 ? '+' : '') + f1(M.offnet(q.S)) + ' in ' + f1(M.offposs(q.S), 0) + ' poss., ' + q.S.g + ' games' : q.S.g + ' games, ' + clock(q.S.min / q.S.g) + ' per game') + '. Click for the player card.' });
      g.appendChild(el('rect', { class: 'hit', x: 0, y: y - rowH / 2, width: w, height: rowH }));
      g.appendChild(el('text', { class: 'name', x: ml - 10, y: y, 'text-anchor': 'end', dy: '0.32em' },
        (i + 1) + '. ' + D.players[q.S.p]));
      g.appendChild(el('rect', { class: 'hbar', x: Math.min(sx(0), sx(q.v)), y: y - 7, width: Math.max(1, Math.abs(sx(q.v) - sx(0))), height: 14, rx: 3 }));
      g.appendChild(el('text', { class: 'value', x: w - mr + 8, y: y, dy: '0.32em' }, f1(q.v, d)));
      s.appendChild(g);
    });
    s.appendChild(el('line', { class: 'ref', x1: sx(avg), x2: sx(avg), y1: mt - 4, y2: h - mb }));
    frame($('leaders'), s);
  }
  function renderScatter(list) {
    const pts = list.map(function (S) { return { S: S, x: M.usg(S), y: M.ts(S) }; })
      .filter(function (q) { return !isNaN(q.x) && !isNaN(q.y); });
    if (!pts.length) { $('scatter').textContent = 'No players pass the filters.'; return; }
    const w = 720, h = 460, ml = 52, mr = 16, mt = 16, mb = 46;
    const xs = pts.map(function (q) { return q.x; }), ys = pts.map(function (q) { return q.y; });
    let x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
    const px = (x1 - x0) * 0.05 || 1, py = (y1 - y0) * 0.05 || 1; x0 -= px; x1 += px; y0 -= py; y1 += py;
    const sx = function (v) { return ml + (v - x0) / (x1 - x0) * (w - ml - mr); };
    const sy = function (v) { return h - mb - (v - y0) / (y1 - y0) * (h - mt - mb); };
    const s = el('svg', { class: 'chart', viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': 'Usage vs true shooting' });
    ticks(y0, y1, 6).forEach(function (t) {
      s.appendChild(el('line', { class: 'grid', x1: ml, x2: w - mr, y1: sy(t), y2: sy(t) }));
      s.appendChild(el('text', { class: 'tick', x: ml - 6, y: sy(t), 'text-anchor': 'end', dy: '0.32em' }, String(t)));
    });
    ticks(x0, x1, 8).forEach(function (t) {
      s.appendChild(el('line', { class: 'grid', x1: sx(t), x2: sx(t), y1: mt, y2: h - mb }));
      s.appendChild(el('text', { class: 'tick', x: sx(t), y: h - mb + 16, 'text-anchor': 'middle' }, String(t)));
    });
    const mean = function (a) { return a.reduce(function (p, v) { return p + v; }, 0) / a.length; };
    s.appendChild(el('line', { class: 'ref', x1: sx(mean(xs)), x2: sx(mean(xs)), y1: mt, y2: h - mb }));
    s.appendChild(el('line', { class: 'ref', x1: ml, x2: w - mr, y1: sy(mean(ys)), y2: sy(mean(ys)) }));
    s.appendChild(el('text', { class: 'axis-label', x: (ml + w - mr) / 2, y: h - 6, 'text-anchor': 'middle' }, 'USG% (share of team possessions used)'));
    s.appendChild(el('text', { class: 'axis-label', transform: 'translate(13,' + (mt + h - mb) / 2 + ') rotate(-90)', 'text-anchor': 'middle' }, 'TS%'));
    const hit = function (q) { return state.q && matches(q.S); };
    // label the searched players, or else the most-used and most-efficient ones
    let labelled = pts.filter(hit);
    if (!labelled.length) {
      const by = function (k) { return pts.slice().sort(function (a, b) { return b[k] - a[k]; }).slice(0, 4); };
      labelled = by('x').concat(by('y').filter(function (q) { return by('x').indexOf(q) < 0; }));
    }
    pts.sort(function (a, b) { return hit(a) - hit(b); }).forEach(function (q) {
      const g = el('g', { class: 'mark plink-svg', tabindex: '0', 'data-p': q.S.p, 'data-tip': D.players[q.S.p] + ' (' + q.S.teams.map(tshort).join(' / ') +
        '): USG ' + f1(q.x) + '%, TS ' + f1(q.y) + '%, ' + f1(q.S.pts / q.S.g) + ' pts per game' });
      g.appendChild(el('circle', { class: 'hit', cx: sx(q.x), cy: sy(q.y), r: 9 }));
      g.appendChild(el('circle', { class: 'dot' + (hit(q) ? ' hi' : ''), cx: sx(q.x), cy: sy(q.y), r: hit(q) ? 6 : 4 }));
      s.appendChild(g);
    });
    const placed = [];
    labelled.slice(0, 12).sort(function (a, b) { return sy(a.y) - sy(b.y); }).forEach(function (q) {
      const label = D.players[q.S.p], lw = 6.2 * label.length;
      let lx = sx(q.x) + 8, ly = sy(q.y) - 7;
      if (lx + lw > w - mr) lx = sx(q.x) - 8 - lw;
      for (let k = 0; k < 6; k++) {
        const over = placed.filter(function (p) { return Math.abs(p[1] - ly) < 13 && lx < p[0] + p[2] && p[0] < lx + lw; });
        if (!over.length) break;
        ly = Math.max.apply(null, over.map(function (p) { return p[1]; })) + 13;
      }
      placed.push([lx, ly, lw]);
      s.appendChild(el('text', { class: 'label halo', x: lx, y: ly }, label));
    });
    frame($('scatter'), s);
  }

  // ---------------------------------------------------------------- controls
  function render() {
    const all = aggregate(filtered());
    maxGames = all.reduce(function (m, S) { return Math.max(m, S.g); }, 0);
    $('f-games').placeholder = String(defaultGames());
    const qual = all.filter(qualifies);
    renderTable(qual.filter(matches));
    renderLeaders(qual);
    renderScatter(qual);
    summarise();
  }
  // one-line summary of the active filters, shown next to the collapsible's title
  function summarise() {
    const bits = [D.label];
    if (state.phase >= 0 && D.phases.length > 1) bits.push(D.phases[state.phase][1]);
    if (state.team >= 0) bits.push(D.teams[state.team][1]);
    const split = $('f-split');
    if (state.split !== 'all') bits.push(split.options[split.selectedIndex].text);
    bits.push((state.games === null ? defaultGames() : state.games) + '+ games');
    bits.push(state.mins + '+ min');
    if (state.q) bits.push('“' + state.q + '”');
    $('filter-summary').textContent = '· ' + bits.join(' · ');
  }
  function options(sel, list, value) {
    list.forEach(function (o) {
      const op = document.createElement('option'); op.value = o[0]; op.textContent = o[1];
      if (String(o[0]) === String(value)) op.selected = true;
      sel.appendChild(op);
    });
  }
  options($('f-phase'), (D.phases.length > 1 ? [[-1, 'All phases']] : []).concat(D.phases.map(function (p, i) { return [i, p[1]]; })), state.phase);
  if (state.phase < 0 && D.phases.length === 1) state.phase = 0;
  options($('f-team'), D.teams.map(function (t, i) { return [i, t[1]]; }).sort(function (a, b) { return a[1].localeCompare(b[1]); }));
  options($('c-stat'), LEAD, state.stat);
  if (FIXED) {  // a team's roster: everyone who played for it, however little
    state.team = D.teams.findIndex(function (t) { return t[0] === FIXED; });
    $('f-team').value = String(state.team);
    state.games = 0; state.mins = 0;
    $('f-games').value = '0'; $('f-mins').value = '0';
  }
  const reset = function () { state.shown = PAGE; render(); };
  $('f-phase').addEventListener('change', function (e) { state.phase = +e.target.value; reset(); });
  $('f-team').addEventListener('change', function (e) { state.team = e.target.value === '' ? -1 : +e.target.value; reset(); });
  $('f-split').addEventListener('change', function (e) { state.split = e.target.value; reset(); });
  $('f-games').addEventListener('input', function (e) { state.games = e.target.value === '' ? null : Math.max(0, +e.target.value); reset(); });
  $('f-mins').addEventListener('input', function (e) { state.mins = Math.max(0, +e.target.value || 0); reset(); });
  $('f-name').addEventListener('input', function (e) { state.q = e.target.value.trim().toLowerCase(); reset(); });
  $('season-pick').addEventListener('change', function (e) { window.location.href = e.target.value; });
  $('c-stat').addEventListener('change', function (e) { state.stat = e.target.value; render(); });
  $('c-n').addEventListener('change', function (e) { state.n = +e.target.value; render(); });
  $('more').addEventListener('click', function () { state.shown += PAGE; render(); });
  function seg(attr) {
    document.querySelectorAll('[data-' + attr + ']').forEach(function (b) {
      b.addEventListener('click', function () {
        state[attr] = b.getAttribute('data-' + attr);
        if (attr === 'view') state.sort = null;  // each view opens on its own default sort
        document.querySelectorAll('[data-' + attr + ']').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)); });
        $('unit-seg').hidden = state.view === 'advanced' || state.view === 'onoff';
        render();
      });
    });
  }
  seg('view'); seg('unit');
  $('csv').addEventListener('click', function () {
    if (!lastCsv) return;
    const body = lastCsv.map(function (r) {
      return r.map(function (v) { v = String(v).replace('−', '-').replace('–', '-'); return /[",]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(',');
    }).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([body], { type: 'text/csv' }));
    a.download = 'euroleague-' + D.label + '-players-' + state.view + (state.view !== 'advanced' && state.view !== 'onoff' ? '-' + state.unit : '') + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
  });
  // remember whether the filters were collapsed (per viewer, best effort)
  // the Filters section always starts collapsed; drop the open/closed state older versions remembered
  try { localStorage.removeItem('el-player-filters'); } catch (e) { /* storage unavailable */ }
  render();
})();

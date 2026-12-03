// Team stats page: aggregates the embedded per-game rows and draws the table and charts.
// Data comes from <script id="team-data">, written by elstats/teams.py.
(function () {
  'use strict';
  const D = JSON.parse(document.getElementById('team-data').textContent);
  const C = {};
  D.cols.forEach(function (c, i) { C[c] = i; });
  const BOX = D.cols.filter(function (c) { return c.indexOf('o_') === 0; }).map(function (c) { return c.slice(2); });
  const SUM = ['min', 'poss'].concat(BOX, BOX.map(function (c) { return 'o_' + c; }));
  const NS = 'http://www.w3.org/2000/svg';
  const $ = function (id) { return document.getElementById(id); };
  const short = function (t) { return (D.teams[t] || {}).short || t; };

  const state = { phase: D.phases.some(function (p) { return p[0] === 'RS'; }) ? 'RS' : 'all', split: 'all',
    view: 'basic', unit: 'game', side: 'team', sort: null, desc: true, preset: 'ortg', hidden: {} };

  // ---------------------------------------------------------------- aggregation
  function filtered() {
    let rows = D.rows.filter(function (r) { return state.phase === 'all' || r[C.phase] === state.phase; });
    const s = state.split;
    if (s === 'home') rows = rows.filter(function (r) { return r[C.home] === 1; });
    if (s === 'away') rows = rows.filter(function (r) { return r[C.home] === 0; });
    if (s === 'won') rows = rows.filter(function (r) { return r[C.won] === 1; });
    if (s === 'lost') rows = rows.filter(function (r) { return r[C.won] === 0; });
    if (s === 'last5' || s === 'last10') {
      const n = s === 'last5' ? 5 : 10, by = {};
      rows.forEach(function (r) { (by[r[C.team]] = by[r[C.team]] || []).push(r); });  // rows are in date order
      rows = [];
      Object.keys(by).forEach(function (t) { rows = rows.concat(by[t].slice(-n)); });
    }
    return rows;
  }
  function empty() { const S = { g: 0, w: 0, l: 0 }; SUM.forEach(function (k) { S[k] = 0; }); return S; }
  function add(S, r) {
    S.g += 1; S.w += r[C.won]; S.l += 1 - r[C.won];
    SUM.forEach(function (k) { S[k] += r[C[k]] || 0; });
  }
  function aggregate(rows) {
    const teams = {}, league = empty();
    rows.forEach(function (r) {
      const t = r[C.team];
      add(teams[t] = teams[t] || empty(), r);
      add(league, r);
    });
    return { teams: teams, league: league, n: Object.keys(teams).length };
  }
  // The opponents' view swaps own and opponent box score totals; games, minutes, possessions stay.
  function flip(S) {
    const F = Object.assign({}, S);
    BOX.forEach(function (c) { F[c] = S['o_' + c]; F['o_' + c] = S[c]; });
    return F;
  }
  function x(S, k) {  // a total, including derived ones
    switch (k) {
      case 'fgm': return S.fg2m + S.fg3m;
      case 'fga': return S.fg2a + S.fg3a;
      case 'fgmiss': return S.fg2a + S.fg3a - S.fg2m - S.fg3m;
      case 'fg2miss': return S.fg2a - S.fg2m;
      case 'fg3miss': return S.fg3a - S.fg3m;
      case 'plays': return S.fg2a + S.fg3a + 0.44 * S.fta + S.tov;
      case 'tposs': return S.fg2a + S.fg3a + 0.44 * S.fta - S.oreb + S.tov;
      case 'stocks': return S.stl + S.blk;
      case 'o_fgm': return S.o_fg2m + S.o_fg3m;
      case 'o_fga': return S.o_fg2a + S.o_fg3a;
      case 'o_fgmiss': return S.o_fg2a + S.o_fg3a - S.o_fg2m - S.o_fg3m;
      case 'o_fg2miss': return S.o_fg2a - S.o_fg2m;
      case 'o_fg3miss': return S.o_fg3a - S.o_fg3m;
      case 'o_plays': return S.o_fg2a + S.o_fg3a + 0.44 * S.o_fta + S.o_tov;
      case 'o_tposs': return S.o_fg2a + S.o_fg3a + 0.44 * S.o_fta - S.o_oreb + S.o_tov;
      default: return S[k];
    }
  }
  const div = function (a, b) { return b ? a / b : NaN; };
  const M = {  // rates from summed totals
    pace: function (S) { return div(S.poss * 40, S.min); },
    ortg: function (S) { return 100 * div(S.pts, S.poss); },
    drtg: function (S) { return 100 * div(S.o_pts, S.poss); },
    net: function (S) { return 100 * div(S.pts - S.o_pts, S.poss); },
    efg: function (S) { return 100 * div(x(S, 'fgm') + 0.5 * S.fg3m, x(S, 'fga')); },
    o_efg: function (S) { return 100 * div(x(S, 'o_fgm') + 0.5 * S.o_fg3m, x(S, 'o_fga')); },
    ts: function (S) { return 100 * div(S.pts, 2 * (x(S, 'fga') + 0.44 * S.fta)); },
    tovp: function (S) { return 100 * div(S.tov, x(S, 'tposs')); },
    o_tovp: function (S) { return 100 * div(S.o_tov, x(S, 'o_tposs')); },
    orebp: function (S) { return 100 * div(S.oreb, S.oreb + S.o_dreb); },
    drebp: function (S) { return 100 * div(S.dreb, S.dreb + S.o_oreb); },
    ftr: function (S) { return 100 * div(S.fta, x(S, 'fga')); },
    o_ftr: function (S) { return 100 * div(S.o_fta, x(S, 'o_fga')); },
    fg3ar: function (S) { return 100 * div(S.fg3a, x(S, 'fga')); },
    astp: function (S) { return 100 * div(S.ast, x(S, 'fgm')); },
    ast100: function (S) { return 100 * div(S.ast, S.poss); },
    tov100: function (S) { return 100 * div(S.tov, S.poss); },
    fg2p: function (S) { return 100 * div(S.fg2m, S.fg2a); },
    fg3p: function (S) { return 100 * div(S.fg3m, S.fg3a); },
    ftp: function (S) { return 100 * div(S.ftm, S.fta); },
    ppg: function (S) { return div(S.pts, S.g); },
    oppg: function (S) { return div(S.o_pts, S.g); },
    rpg: function (S) { return div(S.reb, S.g); },
    orpg: function (S) { return div(S.o_reb, S.g); },
  };

  // ---------------------------------------------------------------- formatting
  function f1(v, d) { return isNaN(v) ? '–' : v.toFixed(d === undefined ? 1 : d).replace('-', '−'); }
  function signed(v) { return isNaN(v) ? '–' : (v > 0 ? '+' : '') + f1(v); }
  function clock(m) { if (isNaN(m)) return '–'; const s = Math.round(m * 60); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }

  // ---------------------------------------------------------------- table
  // kind: count (follows the unit), pct, rate, int, text
  const BASIC = [
    ['g', 'GP', 'int', 'Games played'], ['w', 'W', 'int', 'Wins'], ['l', 'L', 'int', 'Losses'],
    ['min', 'MIN', 'min', 'Minutes'],
    ['pts', 'PTS', 'count', 'Points'], ['o_pts', 'OPP PTS', 'count', 'Points by the other side'],
    ['diff', '+/−', 'count', 'Point difference'],
    ['fg2m', '2PM', 'count'], ['fg2a', '2PA', 'count'], ['fg2p', '2P%', 'pct'],
    ['fg3m', '3PM', 'count'], ['fg3a', '3PA', 'count'], ['fg3p', '3P%', 'pct'],
    ['ftm', 'FTM', 'count'], ['fta', 'FTA', 'count'], ['ftp', 'FT%', 'pct'],
    ['oreb', 'OREB', 'count'], ['dreb', 'DREB', 'count'], ['reb', 'REB', 'count'],
    ['ast', 'AST', 'count'], ['tov', 'TOV', 'count'], ['stl', 'STL', 'count'], ['blk', 'BLK', 'count'],
    ['pf', 'PF', 'count', 'Fouls committed'], ['fd', 'FD', 'count', 'Fouls drawn'],
  ];
  const ADV = [
    ['g', 'GP', 'int'], ['wl', 'W–L', 'text'], ['poss', 'POSS', 'rate', 'Possessions per game'],
    ['pace', 'PACE', 'rate', 'Possessions per 40 minutes'],
    ['ortg', 'ORTG', 'rate', 'Points scored per 100 possessions'],
    ['drtg', 'DRTG', 'rate', 'Points allowed per 100 possessions'], ['net', 'NET', 'signed', 'ORTG − DRTG'],
    ['efg', 'eFG%', 'pct'], ['ts', 'TS%', 'pct'], ['tovp', 'TOV%', 'pct', 'Turnovers per own possession'],
    ['orebp', 'OREB%', 'pct'], ['drebp', 'DREB%', 'pct'],
    ['ftr', 'FT RATE', 'rate', 'FTA per 100 FGA'], ['fg3ar', '3PA RATE', 'rate', 'Share of shots from three, %'],
    ['astp', 'AST%', 'pct', 'Share of made field goals assisted'], ['ast100', 'AST/100', 'rate', 'Assists per 100 possessions'],
    ['o_efg', 'OPP eFG%', 'pct'], ['o_tovp', 'OPP TOV%', 'pct'], ['o_ftr', 'OPP FT RATE', 'rate'],
    ['stocks', 'STOCKS', 'rate', 'Steals + blocks per game'],
  ];
  function cell(S, col, league, nTeams) {
    const k = col[0], kind = col[2];
    if (k === 'wl') return league ? '' : S.w + '–' + S.l;
    if (kind === 'int') return league ? '' : String(S[k]);
    if (k === 'poss') return f1(div(S.poss, S.g));
    if (k === 'stocks') return f1(div(x(S, 'stocks'), S.g));
    if (M[k]) return kind === 'signed' ? signed(M[k](S)) : f1(M[k](S));
    if (k === 'min') {
      if (state.unit === 'total') return league ? f1(S.min / nTeams, 0) : f1(S.min, 0);
      return clock(div(S.min, S.g));
    }
    const v = k === 'diff' ? S.pts - S.o_pts : x(S, k);
    let out;
    if (state.unit === 'total') out = league ? v / nTeams : v;
    else if (state.unit === 'poss') out = 100 * div(v, S.poss);
    else out = div(v, S.g);
    const d = state.unit === 'total' && !league ? 0 : 1;
    return k === 'diff' ? (d ? signed(out) : (out > 0 ? '+' : '') + f1(out, 0)) : f1(out, d);
  }
  function sortValue(S, col) {
    const k = col[0];
    if (k === 'wl') return div(S.w, S.g);
    const t = cell(S, col, false, 1);
    if (k === 'min' && t.indexOf(':') > 0) return div(S.min, S.g);
    const n = parseFloat(t.replace('−', '-').replace('+', ''));
    return isNaN(n) ? -Infinity : n;
  }
  let lastTable = null;
  function renderTable() {
    const agg = aggregate(filtered());
    const cols = state.view === 'basic' ? BASIC : ADV;
    const opp = state.view === 'basic' && state.side === 'opp';
    const get = function (S) { return opp ? flip(S) : S; };
    if (!state.sort || !cols.some(function (c) { return c[0] === state.sort; })) {
      state.sort = state.view === 'basic' ? 'pts' : 'net';
      state.desc = true;
    }
    const sc = cols.find(function (c) { return c[0] === state.sort; });
    const teams = Object.keys(agg.teams).sort(function (a, b) {
      const va = sortValue(get(agg.teams[a]), sc), vb = sortValue(get(agg.teams[b]), sc);
      return (state.desc ? vb - va : va - vb) || short(a).localeCompare(short(b));
    });
    const t = $('team-table');
    t.textContent = '';
    const thead = t.createTHead().insertRow();
    const th0 = document.createElement('th'); th0.textContent = '#'; th0.className = 'num'; thead.appendChild(th0);
    const th1 = document.createElement('th'); th1.textContent = 'Team'; thead.appendChild(th1);
    cols.forEach(function (c) {
      const th = document.createElement('th');
      th.textContent = c[1]; th.className = 'num'; th.scope = 'col'; th.tabIndex = 0;
      if (c[3]) th.title = c[3];
      if (c[0] === state.sort) th.setAttribute('aria-sort', state.desc ? 'descending' : 'ascending');
      const go = function () {
        if (state.sort === c[0]) state.desc = !state.desc;
        else { state.sort = c[0]; state.desc = !/^(drtg|tovp|o_efg|o_ftr|l|tov|pf|o_pts|tov100)$/.test(c[0]); }
        renderTable();
      };
      th.addEventListener('click', go);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      thead.appendChild(th);
    });
    const body = t.createTBody();
    const csv = [['Team'].concat(cols.map(function (c) { return c[1]; }))];
    teams.forEach(function (code, i) {
      const S = get(agg.teams[code]);
      const tr = body.insertRow();
      tr.insertCell().textContent = i + 1; tr.cells[0].className = 'num muted';
      const name = tr.insertCell(); name.textContent = short(code); name.title = (D.teams[code] || {}).name || code;
      const line = [short(code)];
      cols.forEach(function (c) { const td = tr.insertCell(); td.className = 'num'; td.textContent = cell(S, c, false, agg.n); line.push(td.textContent); });
      csv.push(line);
    });
    if (agg.n) {
      const L = get(agg.league);
      const tr = t.createTFoot().insertRow();
      tr.insertCell();
      tr.insertCell().textContent = 'League average';
      cols.forEach(function (c) { const td = tr.insertCell(); td.className = 'num'; td.textContent = cell(L, c, true, agg.n); });
    }
    lastTable = csv;
    const unitTxt = { game: 'per game', total: 'season totals', poss: 'per 100 possessions' }[state.unit];
    $('table-note').textContent = state.view === 'basic'
      ? (opp ? 'What each team allowed: its opponents’ stats, ' : 'Each team’s own stats, ') + unitTxt +
        '. Click a column to sort.'
      : 'Ratings and percentages come from summed totals over the selected games. Click a column to sort.';
  }

  // ---------------------------------------------------------------- charts
  const STATS = [['pts', 'Points'], ['ast', 'Assists'], ['tov', 'Turnovers'], ['oreb', 'Off. rebounds'],
    ['dreb', 'Def. rebounds'], ['reb', 'Rebounds'], ['stl', 'Steals'], ['blk', 'Blocks'], ['fga', 'FGA'],
    ['fgm', 'FG made'], ['fgmiss', 'FG missed'], ['fg2a', '2PA'], ['fg2m', '2P made'], ['fg2miss', '2P missed'],
    ['fg3a', '3PA'], ['fg3m', '3P made'], ['fg3miss', '3P missed'], ['fta', 'FTA'], ['ftm', 'FT made'],
    ['pf', 'Fouls'], ['fd', 'Fouls drawn'], ['plays', 'Plays (FGA + 0.44 FTA + TOV)']];
  const STAT_LIST = STATS.concat(STATS.map(function (s) { return ['o_' + s[0], 'Opp. ' + s[1].charAt(0).toLowerCase() + s[1].slice(1)]; }),
    [['poss', 'Possessions'], ['g', 'Games'], ['min', 'Minutes']]);
  const statName = function (k) { return (STAT_LIST.find(function (s) { return s[0] === k; }) || [k, k])[1]; };
  function scaleFor(den) {
    if (den === 'poss' || den === 'plays' || den === 'o_plays') return [100, 'per 100 ' + (den === 'poss' ? 'possessions' : 'plays')];
    if (den === 'min') return [40, 'per 40 minutes'];
    if (den === 'g') return [1, 'per game'];
    const n = statName(den);
    return [1, 'per ' + (/^[A-Z][A-Z0-9]/.test(n) ? n : n.charAt(0).toLowerCase() + n.slice(1))];
  }
  const BAD = ['tov', 'pf', 'fgmiss', 'fg2miss', 'fg3miss'];
  function customMetric(a, b) {
    const s = scaleFor(b), opp = a.indexOf('o_') === 0, bad = BAD.indexOf(opp ? a.slice(2) : a) >= 0;
    return { label: statName(a) + ' ' + s[1], better: opp !== bad ? 'low' : 'high',
      fn: function (S) { return s[0] * div(x(S, a), x(S, b)); } };
  }
  const MET = {
    ortg: { label: 'Offensive rating (points per 100 possessions)', fn: M.ortg, better: 'high' },
    drtg: { label: 'Defensive rating (points allowed per 100 possessions)', fn: M.drtg, better: 'low' },
    net: { label: 'Net rating (ORTG − DRTG)', fn: M.net, better: 'high' },
    pace: { label: 'Pace (possessions per 40 minutes)', fn: M.pace, better: 'none' },
    ppg: { label: 'Points per game', fn: M.ppg, better: 'high' },
    oppg: { label: 'Points allowed per game', fn: M.oppg, better: 'low' },
    fg2p: { label: '2-point FG%', fn: M.fg2p, better: 'high' },
    fg3p: { label: '3-point FG%', fn: M.fg3p, better: 'high' },
    efg: { label: 'Effective FG%', fn: M.efg, better: 'high' },
    rpg: { label: 'Rebounds per game', fn: M.rpg, better: 'high' },
    orpg: { label: 'Opponent rebounds per game', fn: M.orpg, better: 'low' },
    ast100: { label: 'Assists per 100 possessions', fn: M.ast100, better: 'high' },
    tov100: { label: 'Turnovers per 100 possessions', fn: M.tov100, better: 'low' },
  };
  const PRESETS = [['ortg', 'Offensive rating'], ['drtg', 'Defensive rating'], ['net', 'Net rating'],
    ['landscape', 'Efficiency landscape (ORTG vs DRTG)'], ['pace', 'Pace'], ['ppg', 'Points per game'],
    ['oppg', 'Points allowed per game'], ['fg2p', '2P%'], ['fg3p', '3P%'], ['efg', 'eFG%'],
    ['rpg', 'Rebounds per game'], ['orpg', 'Opponent rebounds per game'], ['ast100', 'Assists per 100 possessions'],
    ['tov100', 'Turnovers per 100 possessions'], ['shoot', '2P% vs 3P%'], ['custom', 'Custom: build your own metric']];

  function el(tag, attrs, text) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function ticks(lo, hi, n) {
    const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    const step = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).find(function (s) { return s >= raw; }) || raw;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-3; v += step) out.push(+v.toFixed(6));
    return out;
  }
  function svgFrame(w, h, label) {
    const s = el('svg', { class: 'chart', viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': label });
    return s;
  }
  function mark(parent, tip) {
    const g = el('g', { class: 'mark row', 'data-tip': tip, tabindex: '0' });
    parent.appendChild(g);
    return g;
  }
  function rankText(i) {
    const s = ['th', 'st', 'nd', 'rd'], v = (i + 1) % 100;
    return (i + 1) + (s[(v - 20) % 10] || s[v] || s[0]);
  }

  // Ranked lollipop: each team's value against the league average (dashed line).
  let cd = 1;  // decimals for chart values, set per chart from the league average
  function digits(v) { v = Math.abs(v); return v < 1 ? 3 : v < 10 ? 2 : 1; }
  function fc(v) { return f1(v, cd); }
  function rankChart(points, avg, met) {
    cd = digits(avg);
    const rowH = 24, ml = 124, mr = 52, mt = 8, mb = 40, w = 720, h = mt + mb + rowH * points.length;
    const vals = points.map(function (p) { return p.v; }).concat([avg]);
    let lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    const pad = (hi - lo) * 0.06 || 1; lo -= pad; hi += pad;
    const sx = function (v) { return ml + (v - lo) / (hi - lo) * (w - ml - mr); };
    const s = svgFrame(w, h, met.label);
    ticks(lo, hi, 7).forEach(function (t) {
      s.appendChild(el('line', { class: 'grid', x1: sx(t), x2: sx(t), y1: mt, y2: h - mb }));
      s.appendChild(el('text', { class: 'tick', x: sx(t), y: h - mb + 16, 'text-anchor': 'middle' }, String(t)));
    });
    s.appendChild(el('line', { class: 'ref', x1: sx(avg), x2: sx(avg), y1: mt, y2: h - mb }));
    s.appendChild(el('text', { class: 'tick ref-label', x: sx(avg), y: h - 6, 'text-anchor': 'middle' }, 'league avg ' + fc(avg)));
    points.forEach(function (p, i) {
      const y = mt + rowH * (i + 0.5);
      const good = met.better === 'none' ? null : (met.better === 'high' ? p.v >= avg : p.v <= avg);
      const cls = good === null ? '' : (good ? ' up' : ' down');
      const diff = p.v - avg;
      const g = mark(s, short(p.t) + ': ' + fc(p.v) + ' · ' + rankText(i, points.length) + ' of ' + points.length +
        ' · ' + fc(Math.abs(diff)) + (diff >= 0 ? ' above' : ' below') + ' the league average');
      g.appendChild(el('rect', { class: 'hit', x: 0, y: y - rowH / 2, width: w, height: rowH }));
      g.appendChild(el('text', { class: 'name', x: ml - 10, y: y, 'text-anchor': 'end', dy: '0.32em' }, (i + 1) + '. ' + short(p.t)));
      g.appendChild(el('line', { class: 'bar' + (cls || ' flat'), x1: sx(avg), x2: sx(p.v), y1: y, y2: y }));
      g.appendChild(el('circle', { class: 'dot' + (cls || ' hi'), cx: sx(p.v), cy: y, r: 5.5 }));
      g.appendChild(el('text', { class: 'value', x: w - mr + 8, y: y, dy: '0.32em' }, fc(p.v)));
    });
    return s;
  }

  // Scatter of two metrics with league-average guides; invertY puts low values at the top.
  function scatterChart(points, ax, ay, mx, my, invertY) {
    const w = 720, h = 480, ml = 52, mr = 16, mt = 16, mb = 46;
    const xs = points.map(function (p) { return p.x; }), ys = points.map(function (p) { return p.y; });
    let x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
    const px = (x1 - x0) * 0.08 || 1, py = (y1 - y0) * 0.08 || 1; x0 -= px; x1 += px; y0 -= py; y1 += py;
    const sx = function (v) { return ml + (v - x0) / (x1 - x0) * (w - ml - mr); };
    const sy = function (v) { const f = (v - y0) / (y1 - y0); return invertY ? mt + f * (h - mt - mb) : h - mb - f * (h - mt - mb); };
    const s = svgFrame(w, h, mx.label + ' vs ' + my.label);
    const dx = digits(ax), dy = digits(ay);
    ticks(y0, y1, 6).forEach(function (t) {
      s.appendChild(el('line', { class: 'grid', x1: ml, x2: w - mr, y1: sy(t), y2: sy(t) }));
      s.appendChild(el('text', { class: 'tick', x: ml - 6, y: sy(t), 'text-anchor': 'end', dy: '0.32em' }, String(t)));
    });
    ticks(x0, x1, 8).forEach(function (t) {
      s.appendChild(el('line', { class: 'grid', x1: sx(t), x2: sx(t), y1: mt, y2: h - mb }));
      s.appendChild(el('text', { class: 'tick', x: sx(t), y: h - mb + 16, 'text-anchor': 'middle' }, String(t)));
    });
    s.appendChild(el('line', { class: 'ref', x1: sx(ax), x2: sx(ax), y1: mt, y2: h - mb }));
    s.appendChild(el('line', { class: 'ref', x1: ml, x2: w - mr, y1: sy(ay), y2: sy(ay) }));
    s.appendChild(el('text', { class: 'axis-label', x: (ml + w - mr) / 2, y: h - 6, 'text-anchor': 'middle' }, mx.label));
    s.appendChild(el('text', { class: 'axis-label', transform: 'translate(13,' + (mt + h - mb) / 2 + ') rotate(-90)',
      'text-anchor': 'middle' }, my.label + (invertY ? ' (lower is higher up)' : '')));
    points.forEach(function (p) {
      const g = mark(s, short(p.t) + ': ' + mx.short + ' ' + f1(p.x, dx) + ', ' + my.short + ' ' + f1(p.y, dy));
      g.appendChild(el('circle', { class: 'hit', cx: sx(p.x), cy: sy(p.y), r: 11 }));
      g.appendChild(el('circle', { class: 'dot hi', cx: sx(p.x), cy: sy(p.y), r: 5 }));
    });
    const placed = [];
    points.slice().sort(function (a, b) { return sy(a.y) - sy(b.y); }).forEach(function (p) {
      const label = short(p.t), lw = 6.2 * label.length;
      let lx = sx(p.x) + 8, ly = sy(p.y) - 7;
      if (lx + lw > w - mr) lx = sx(p.x) - 8 - lw;
      for (let k = 0; k < 6; k++) {
        const hit = placed.filter(function (q) { return Math.abs(q[1] - ly) < 13 && lx < q[0] + q[2] && q[0] < lx + lw; });
        if (!hit.length) break;
        ly = Math.max.apply(null, hit.map(function (q) { return q[1]; })) + 13;
      }
      placed.push([lx, ly, lw]);
      s.appendChild(el('text', { class: 'label halo', x: lx, y: ly }, label));
    });
    return s;
  }

  function renderChart() {
    const agg = aggregate(filtered());
    const teams = Object.keys(agg.teams).filter(function (t) { return !state.hidden[t]; });
    const box = $('chart');
    box.textContent = '';
    const p = state.preset;
    $('custom').hidden = p !== 'custom';
    let title = '', caption = '';
    const wrap = document.createElement('div'); wrap.className = 'chart-wrap';
    if (!teams.length) {
      box.textContent = 'No teams selected.';
      $('c-title').textContent = ''; $('c-caption').textContent = '';
      return;
    }
    let pair = null;
    if (p === 'landscape') pair = [Object.assign({ short: 'ORTG' }, MET.ortg), Object.assign({ short: 'DRTG' }, MET.drtg), true];
    if (p === 'shoot') pair = [Object.assign({ short: '3P%' }, MET.fg3p), Object.assign({ short: '2P%' }, MET.fg2p), false];
    if (p === 'custom' && $('c-two').checked) {
      const a = customMetric($('c-a1').value, $('c-b1').value), b = customMetric($('c-a2').value, $('c-b2').value);
      pair = [Object.assign({ short: a.label }, a), Object.assign({ short: b.label }, b), false];
    }
    if (pair) {
      const pts = teams.map(function (t) { return { t: t, x: pair[0].fn(agg.teams[t]), y: pair[1].fn(agg.teams[t]) }; })
        .filter(function (q) { return !isNaN(q.x) && !isNaN(q.y); });
      wrap.appendChild(scatterChart(pts, pair[0].fn(agg.league), pair[1].fn(agg.league), pair[0], pair[1], pair[2]));
      title = p === 'landscape' ? 'Efficiency landscape' : pair[1].label + ' vs ' + pair[0].label;
      caption = p === 'landscape'
        ? 'Each dot is a team. Right means a better offense, higher up a better defense (the DRTG axis is reversed), so the top right holds teams good at both. Dashed lines are league averages.'
        : 'Each dot is a team. Dashed lines are league averages.';
    } else {
      const met = p === 'custom' ? customMetric($('c-a1').value, $('c-b1').value) : MET[p];
      const pts = teams.map(function (t) { return { t: t, v: met.fn(agg.teams[t]) }; }).filter(function (q) { return !isNaN(q.v); });
      pts.sort(function (a, b) { return met.better === 'low' ? a.v - b.v : b.v - a.v; });
      wrap.appendChild(rankChart(pts, met.fn(agg.league), met));
      title = met.label;
      caption = 'Ranked ' + (met.better === 'low' ? 'lowest first (lower is better)' : 'highest first') +
        '. Each line runs from the dashed league average to the team’s value' +
        (met.better === 'none' ? '.' : ': blue is better than average, red is worse.');
    }
    box.appendChild(wrap);
    $('c-title').textContent = title;
    $('c-caption').textContent = caption;
  }

  // ---------------------------------------------------------------- controls
  function options(sel, list, value) {
    sel.textContent = '';
    list.forEach(function (o) {
      const op = document.createElement('option'); op.value = o[0]; op.textContent = o[1];
      if (o[0] === value) op.selected = true;
      sel.appendChild(op);
    });
  }
  function render() { renderTable(); renderChart(); summarise(); }
  // one-line summary of the active filters, shown next to the collapsible's title
  function summarise() {
    const bits = [D.label];
    const ph = $('f-phase'), split = $('f-split');
    if (D.phases.length > 1 && ph.selectedIndex >= 0) bits.push(ph.options[ph.selectedIndex].text);
    bits.push(split.options[split.selectedIndex].text);
    $('filter-summary').textContent = '· ' + bits.join(' · ');
  }

  options($('f-phase'), (D.phases.length > 1 ? [['all', 'All phases']] : []).concat(D.phases), state.phase);
  if (state.phase === 'all' && D.phases.length === 1) state.phase = D.phases[0][0];
  $('f-phase').addEventListener('change', function (e) { state.phase = e.target.value; render(); });
  $('f-split').addEventListener('change', function (e) { state.split = e.target.value; render(); });
  $('season-pick').addEventListener('change', function (e) { window.location.href = e.target.value; });
  function seg(attr, key) {
    document.querySelectorAll('[data-' + attr + ']').forEach(function (b) {
      b.addEventListener('click', function () {
        state[key] = b.getAttribute('data-' + attr);
        document.querySelectorAll('[data-' + attr + ']').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)); });
        $('unit-seg').hidden = $('side-seg').hidden = state.view !== 'basic';
        renderTable();
      });
    });
  }
  seg('view', 'view'); seg('unit', 'unit'); seg('side', 'side');
  $('csv').addEventListener('click', function () {
    if (!lastTable) return;
    const text = lastTable.map(function (r) {
      return r.map(function (v) { v = String(v).replace('−', '-').replace('–', '-'); return /[",]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(',');
    }).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' }));
    a.download = 'euroleague-' + D.label + '-team-' + state.view + (state.view === 'basic' ? '-' + state.side + '-' + state.unit : '') + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
  });

  options($('c-preset'), PRESETS, state.preset);
  options($('c-a1'), STAT_LIST, 'pts'); options($('c-b1'), STAT_LIST, 'poss');
  options($('c-a2'), STAT_LIST, 'o_pts'); options($('c-b2'), STAT_LIST, 'poss');
  $('c-preset').addEventListener('change', function (e) { state.preset = e.target.value; renderChart(); });
  ['c-a1', 'c-b1', 'c-a2', 'c-b2'].forEach(function (id) { $(id).addEventListener('change', renderChart); });
  $('c-two').addEventListener('change', function (e) { $('c-second').hidden = !e.target.checked; renderChart(); });

  const chips = $('team-chips');
  Object.keys(D.teams).sort(function (a, b) { return short(a).localeCompare(short(b)); }).forEach(function (t) {
    const l = document.createElement('label'); l.className = 'chip';
    const c = document.createElement('input'); c.type = 'checkbox'; c.checked = true;
    c.addEventListener('change', function () { state.hidden[t] = !c.checked; renderChart(); });
    l.appendChild(c); l.appendChild(document.createTextNode(' ' + short(t)));
    chips.appendChild(l);
  });

  const det = $('filters');
  try { if (localStorage.getItem('el-team-filters') === 'closed') det.open = false; } catch (e) { /* storage unavailable */ }
  det.addEventListener('toggle', function () {
    try { localStorage.setItem('el-team-filters', det.open ? 'open' : 'closed'); } catch (e) { /* ignore */ }
  });
  render();
})();

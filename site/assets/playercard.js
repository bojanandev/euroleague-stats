// Player card: opens over the player stats page (season or team page) when a player's name is clicked.
// Shows season averages, percentile ranks against players of the same position, a game-by-game
// trend, a shot chart and the game log. Rows come from the player stats page's data
// (window.EL_PLAYER_DATA, see elstats/players.py); shots load on first use from data/shots.js.
(function () {
  'use strict';
  const D = window.EL_PLAYER_DATA;
  if (!D) return;
  const C = {};
  D.cols.forEach(function (c, i) { C[c] = i; });
  const NS = 'http://www.w3.org/2000/svg';
  const POS = { G: 'Guard', F: 'Forward', C: 'Center' };
  const POS_PL = { G: 'guards', F: 'forwards', C: 'centers' };
  const tshort = function (i) { return D.teams[i] ? D.teams[i][1] : ''; };
  const div = function (a, b) { return b ? a / b : NaN; };
  const f1 = function (v, d) { return isNaN(v) ? '–' : v.toFixed(d === undefined ? 1 : d).replace('-', '−'); };
  const sgn = function (v, d) { return isNaN(v) ? '–' : (v > 0 ? '+' : '') + f1(v, d); };
  function clock(m) { if (isNaN(m)) return '–'; const s = Math.round(m * 60); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
  function h(tag, cls, txt) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt !== undefined) e.textContent = txt;
    return e;
  }
  function el(tag, attrs, txt) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (txt !== undefined) e.textContent = txt;
    return e;
  }

  // ---------------------------------------------------------------- totals
  const SUM = D.cols.slice(C.min);
  function total(rows) {
    const S = { g: rows.length, gs: 0 };
    SUM.forEach(function (k) { S[k] = 0; });
    S.cgp = 0; S.cw = 0; S.tcg = 0; S.tcw = 0;
    rows.forEach(function (r) {
      S.gs += r[C.start]; SUM.forEach(function (k) { S[k] += r[C[k]]; });
      if (C.cgame !== undefined && r[C.cgame]) { S.tcg += 1; S.tcw += r[C.won]; }    // his team's game had clutch time
      if (C.cmin !== undefined && r[C.cmin] > 0) { S.cgp += 1; S.cw += r[C.won]; }  // and he played in it
    });
    S.reb = S.oreb + S.dreb; S.fgm = S.fg2m + S.fg3m; S.fga = S.fg2a + S.fg3a;
    if (C.cmin !== undefined) { S.creb = S.coreb + S.cdreb; S.cfgm = S.cfg2m + S.cfg3m; S.cfga = S.cfg2a + S.cfg3a; }
    return S;
  }
  // [key, label, value(S), decimals, higher is better, needs]
  const STATS = [
    ['pts', 'Points', function (S) { return div(S.pts, S.g); }],
    ['reb', 'Rebounds', function (S) { return div(S.reb, S.g); }],
    ['oreb', 'Off. rebounds', function (S) { return div(S.oreb, S.g); }],
    ['ast', 'Assists', function (S) { return div(S.ast, S.g); }],
    ['stl', 'Steals', function (S) { return div(S.stl, S.g); }],
    ['blk', 'Blocks', function (S) { return div(S.blk, S.g); }],
    ['tov', 'Turnovers', function (S) { return div(S.tov, S.g); }, 1, false],
    ['fd', 'Fouls drawn', function (S) { return div(S.fd, S.g); }],
    ['pir', 'PIR', function (S) { return div(S.pir, S.g); }],
    ['ts', 'TS%', function (S) { return 100 * div(S.pts, 2 * (S.fga + 0.44 * S.fta)); }, 1, true, function (S) { return S.fga >= 2 * S.g; }],
    ['fg3p', '3P%', function (S) { return 100 * div(S.fg3m, S.fg3a); }, 1, true, function (S) { return S.fg3a >= S.g; }],
    ['ftp', 'FT%', function (S) { return 100 * div(S.ftm, S.fta); }, 1, true, function (S) { return S.fta >= 15; }],
    ['ufgp', 'Unassisted %', function (S) { return 100 * div(S.fgm - S.a2m - S.a3m, S.fgm); }, 0, true, function (S) { return S.a2m !== undefined && S.fgm >= S.g; }],
    ['usg', 'USG%', function (S) { return 100 * div(S.upos, S.tupos); }],
    ['asttov', 'AST/TOV', function (S) { return div(S.ast, S.tov); }, 2, true, function (S) { return S.ast + S.tov >= 10; }],
  ];

  // the comparison pool: players of the phase with a regular role (40% of the most games, 10+ minutes a game)
  const poolCache = {};
  function pool(phase) {
    if (poolCache[phase]) return poolCache[phase];
    const by = {};
    D.rows.forEach(function (r) { if (r[C.phase] === phase) (by[r[C.p]] = by[r[C.p]] || []).push(r); });
    const all = Object.keys(by).map(function (p) { const S = total(by[p]); S.p = +p; return S; });
    const most = all.reduce(function (m, S) { return Math.max(m, S.g); }, 0);
    const out = all.filter(function (S) { return S.g >= Math.ceil(0.4 * most) && S.min / S.g >= 10; });
    out.minGames = Math.ceil(0.4 * most);
    return (poolCache[phase] = out);
  }
  function percentile(v, values, higher) {
    if (isNaN(v) || !values.length) return NaN;
    let below = 0, equal = 0;
    values.forEach(function (x) { if (higher ? x < v : x > v) below++; else if (x === v) equal++; });
    return 100 * (below + 0.5 * equal) / values.length;
  }

  // ---------------------------------------------------------------- dialog
  let dlg, state;
  function build() {
    dlg = h('dialog', 'pc');
    dlg.setAttribute('aria-labelledby', 'pc-name');
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });  // click outside the card
    dlg.addEventListener('close', function () {
      if (location.hash.indexOf('#player-') === 0) history.replaceState(null, '', location.pathname + location.search);
    });
    document.body.appendChild(dlg);
  }

  function open(p) {
    if (!dlg) build();
    const rows = D.rows.filter(function (r) { return r[C.p] === p; });
    if (!rows.length) return;
    const phases = [];
    rows.forEach(function (r) { if (phases.indexOf(r[C.phase]) < 0) phases.push(r[C.phase]); });
    phases.sort(function (a, b) { return a - b; });
    state = { p: p, rows: rows, phases: phases, phase: phases[0], trend: 'pts', shots: 'zones' };
    render();
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
    history.replaceState(null, '', '#player-' + encodeURIComponent(D.ids ? D.ids[p] : p));
  }

  function render() {
    const p = state.p, rows = state.rows.filter(function (r) { return r[C.phase] === state.phase; });
    const S = total(rows);
    const bio = (D.bio || [])[p] || ['', 0, '', ''];
    const teams = [];
    state.rows.forEach(function (r) { if (teams.indexOf(r[C.t]) < 0) teams.push(r[C.t]); });
    dlg.textContent = '';
    const card = h('div', 'pc-card');
    dlg.appendChild(card);

    // head
    const head = h('div', 'pc-head');
    const title = h('div');
    const name = h('h2', 'pc-name', D.players[p]); name.id = 'pc-name';
    title.appendChild(name);
    const bits = [teams.map(tshort).join(' / ')];
    if (bio[0]) bits.push(POS[bio[0]]);
    if (bio[1]) bits.push(bio[1] + ' cm');
    if (bio[2]) {
      const b = new Date(bio[2]), now = new Date();
      let age = now.getFullYear() - b.getFullYear();
      if (now < new Date(now.getFullYear(), b.getMonth(), b.getDate())) age--;
      bits.push('age ' + age);
    }
    if (bio[3]) bits.push(bio[3]);
    title.appendChild(h('p', 'meta', bits.join(' · ')));
    head.appendChild(title);
    const close = h('button', 'pc-close', '×');
    close.type = 'button'; close.setAttribute('aria-label', 'Close player card');
    close.addEventListener('click', function () { dlg.close(); });
    head.appendChild(close);
    card.appendChild(head);

    if (state.phases.length > 1) {
      const seg = h('div', 'seg'); seg.setAttribute('role', 'group'); seg.setAttribute('aria-label', 'Phase');
      state.phases.forEach(function (ph) {
        const b = h('button', '', D.phases[ph][1]); b.type = 'button';
        b.setAttribute('aria-pressed', String(ph === state.phase));
        b.addEventListener('click', function () { state.phase = ph; render(); });
        seg.appendChild(b);
      });
      const c = h('div', 'controls'); c.appendChild(seg); card.appendChild(c);
    }

    // averages
    const tiles = h('div', 'tiles pc-tiles');
    [['Games', String(S.g), S.gs + ' started'], ['Minutes', clock(S.min / S.g), 'per game'],
      ['Points', f1(S.pts / S.g), f1(40 * div(S.pts, S.min)) + ' per 40'], ['Rebounds', f1(S.reb / S.g), f1(S.oreb / S.g) + ' offensive'],
      ['Assists', f1(S.ast / S.g), f1(S.tov / S.g) + ' turnovers'], ['PIR', f1(S.pir / S.g), sgn(S.pm / S.g) + ' plus-minus'],
      ['TS%', f1(100 * div(S.pts, 2 * (S.fga + 0.44 * S.fta))), 'FG ' + S.fgm + '/' + S.fga],
      ['3P%', f1(100 * div(S.fg3m, S.fg3a)), S.fg3m + '/' + S.fg3a]].forEach(function (t) {
      const d = h('div', 'tile');
      d.appendChild(h('div', 'tile-label', t[0])); d.appendChild(h('div', 'tile-value', t[1])); d.appendChild(h('div', 'tile-sub', t[2]));
      tiles.appendChild(d);
    });
    card.appendChild(tiles);

    const grid = h('div', 'pc-grid');
    card.appendChild(grid);
    grid.appendChild(ranks(S, bio[0]));
    grid.appendChild(shotsBox());
    if (C.cmin !== undefined) card.appendChild(clutch(S));
    card.appendChild(trend(rows));
    card.appendChild(gameLog(rows));
  }

  // ---------------------------------------------------------------- percentile ranks
  function ranks(S, pos) {
    const box = h('section', 'pc-sec');
    const all = pool(state.phase);
    let peers = pos ? all.filter(function (x) { return ((D.bio || [])[x.p] || [''])[0] === pos; }) : all;
    if (peers.length < 10) peers = all;
    const vs = peers === all ? 'all players' : POS_PL[pos];
    box.appendChild(h('h3', '', 'Percentile ranks vs ' + vs));
    const qualifies = S.g >= all.minGames && S.min / S.g >= 10;
    const note = 'Against ' + peers.length + ' ' + vs + ' with ' + all.minGames + '+ games and 10+ minutes a game in the ' +
      D.phases[state.phase][1].toLowerCase() + '. Per game, except the percentages. 100 = best.' +
      (qualifies ? '' : ' He has not reached that playing time, so read his ranks with care.');
    const list = h('div', 'pc-ranks');
    STATS.forEach(function (st) {
      const higher = st[4] !== false, d = st[3] === undefined ? 1 : st[3];
      const v = st[2](S);
      const ok = !st[5] || st[5](S);
      const vals = peers.filter(function (x) { return !st[5] || st[5](x); }).map(st[2]).filter(function (x) { return !isNaN(x); });
      const pc = ok ? percentile(v, vals, higher) : NaN;
      const row = h('div', 'pc-rank');
      row.appendChild(h('span', 'pc-rank-label', st[1]));
      const bar = h('span', 'pc-bar');
      const fill = h('span', pc >= 67 ? 'good' : pc < 33 ? 'bad' : '');
      fill.style.width = (isNaN(pc) ? 0 : Math.max(2, pc)) + '%';
      bar.appendChild(fill);
      row.appendChild(bar);
      row.appendChild(h('span', 'pc-rank-num', isNaN(pc) ? '–' : String(Math.round(pc))));
      row.appendChild(h('span', 'pc-rank-val muted', f1(v, d)));
      row.title = ok ? st[1] + ': ' + f1(v, d) + ', better than ' + Math.round(pc) + '% of ' + vs : st[1] + ': too few attempts to rank';
      list.appendChild(row);
    });
    box.appendChild(list);
    box.appendChild(h('p', 'muted pc-note', note));
    return box;
  }

  // ---------------------------------------------------------------- clutch
  function clutch(S) {
    const box = h('section', 'pc-sec');
    box.appendChild(h('h3', '', 'In the clutch'));
    const what = 'Clutch time is the last 5 minutes of the 4th quarter and overtime with the score within 5.';
    if (!S.cgp) {
      box.appendChild(h('p', 'muted pc-note', (S.tcg ? 'His team played ' + S.tcg + ' clutch ' + (S.tcg === 1 ? 'game' : 'games') +
        ' (' + S.tcw + '–' + (S.tcg - S.tcw) + ') but he was not on the court in clutch time. ' : 'No clutch time in his games. ') + what));
      return box;
    }
    const ts = function (p, a, f) { return 100 * div(p, 2 * (a + 0.44 * f)); };
    const cts = ts(S.cpts, S.cfga, S.cfta), all = ts(S.pts, S.fga, S.fta);
    const cp40 = 40 * div(S.cpts, S.cmin), p40 = 40 * div(S.pts, S.min);
    const tiles = h('div', 'tiles pc-tiles');
    [['Clutch games', String(S.cgp), 'team ' + S.cw + '–' + (S.cgp - S.cw) + ' in them'],
      ['Minutes', clock(S.cmin / S.cgp), f1(S.cmin, 0) + ' in all'],
      ['Points', f1(S.cpts / S.cgp), f1(cp40) + ' per 40 (' + f1(p40) + ' overall)'],
      ['TS%', f1(cts), f1(all) + ' overall'],
      ['FG', S.cfgm + '/' + S.cfga, '3P ' + S.cfg3m + '/' + S.cfg3a],
      ['FT', S.cftm + '/' + S.cfta, f1(100 * div(S.cftm, S.cfta)) + '%'],
      ['AST / TOV', S.cast + ' / ' + S.ctov, S.creb + ' reb, ' + S.cstl + ' stl, ' + S.cblk + ' blk'],
      ['Plus-minus', sgn(S.cpm, 0), sgn(40 * div(S.cpm, S.cmin)) + ' per 40']].forEach(function (t) {
      const d = h('div', 'tile');
      d.appendChild(h('div', 'tile-label', t[0])); d.appendChild(h('div', 'tile-value', t[1])); d.appendChild(h('div', 'tile-sub', t[2]));
      tiles.appendChild(d);
    });
    box.appendChild(tiles);
    box.appendChild(h('p', 'muted pc-note', what + ' His team played ' + S.tcg + ' clutch ' + (S.tcg === 1 ? 'game' : 'games') + ' (' + S.tcw + '–' +
      (S.tcg - S.tcw) + ') in the games he played; he was on the court in clutch time in ' + S.cgp + '. Per game numbers are per clutch game.'));
    return box;
  }

  // ---------------------------------------------------------------- trend
  const TREND = [['pts', 'Points'], ['pir', 'PIR'], ['reb', 'Rebounds'], ['ast', 'Assists'], ['min', 'Minutes'], ['pm', 'Plus-minus']];
  function trend(rows) {
    const box = h('section', 'pc-sec');
    const top = h('div', 'pc-sec-head');
    top.appendChild(h('h3', '', 'Game by game'));
    const sel = h('select'); sel.setAttribute('aria-label', 'Stat');
    TREND.forEach(function (t) { const o = h('option', '', t[1]); o.value = t[0]; o.selected = t[0] === state.trend; sel.appendChild(o); });
    sel.addEventListener('change', function () { state.trend = sel.value; box.replaceWith(trend(rows)); });
    top.appendChild(sel);
    box.appendChild(top);
    const k = state.trend;
    const val = function (r) { return k === 'reb' ? r[C.oreb] + r[C.dreb] : r[C[k]]; };
    const vs = rows.map(val);
    const n = vs.length;
    const w = 720, ht = 220, ml = 40, mr = 12, mt = 12, mb = 28;
    let lo = Math.min(0, Math.min.apply(null, vs)), hi = Math.max(1, Math.max.apply(null, vs));
    const sx = function (i) { return ml + (n === 1 ? 0.5 : (i + 0.5) / n) * (w - ml - mr); };
    const sy = function (v) { return ht - mb - (v - lo) / (hi - lo) * (ht - mt - mb); };
    const s = el('svg', { class: 'chart', viewBox: '0 0 ' + w + ' ' + ht, role: 'img', 'aria-label': TREND.find(function (t) { return t[0] === k; })[1] + ' by game' });
    const step = Math.max(1, Math.ceil((hi - lo) / 5 / 5) * 5);
    for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) {
      s.appendChild(el('line', { class: t === 0 ? 'zero' : 'grid', x1: ml, x2: w - mr, y1: sy(t), y2: sy(t) }));
      s.appendChild(el('text', { x: ml - 6, y: sy(t), 'text-anchor': 'end', dy: '0.32em' }, String(t)));
    }
    const bw = Math.max(2, Math.min(18, (w - ml - mr) / n * 0.6));
    rows.forEach(function (r, i) {
      const g = D.games[r[C.g]], opp = tshort(r[C.home] ? g[2] : g[1]);
      const v = vs[i];
      const m = el('g', { class: 'mark', tabindex: '0', 'data-tip': g[0] + ' ' + (r[C.home] ? 'vs ' : 'at ') + opp + ' (' +
        (r[C.won] ? 'W' : 'L') + '): ' + (k === 'min' ? clock(v) : (k === 'pm' ? sgn(v, 0) : String(v))) });
      m.appendChild(el('rect', { class: 'hit', x: sx(i) - bw, y: mt, width: 2 * bw, height: ht - mt - mb }));
      m.appendChild(el('rect', { class: 'pc-gbar ' + (r[C.won] ? 'w' : 'l'), x: sx(i) - bw / 2, y: Math.min(sy(0), sy(v)), width: bw,
        height: Math.max(1, Math.abs(sy(v) - sy(0))), rx: 2 }));
      s.appendChild(m);
      if (n <= 40 || i % Math.ceil(n / 20) === 0) s.appendChild(el('text', { x: sx(i), y: ht - mb + 16, 'text-anchor': 'middle' }, String(r[C.round])));
    });
    // rolling 5-game average
    if (n >= 5) {
      let d = '';
      for (let i = 4; i < n; i++) {
        const a = vs.slice(i - 4, i + 1).reduce(function (x, y) { return x + y; }, 0) / 5;
        d += (d ? ' L ' : 'M ') + sx(i).toFixed(1) + ' ' + sy(a).toFixed(1);
      }
      s.appendChild(el('path', { class: 'pc-roll', d: d }));
    }
    const avg = vs.reduce(function (x, y) { return x + y; }, 0) / n;
    s.appendChild(el('line', { class: 'ref', x1: ml, x2: w - mr, y1: sy(avg), y2: sy(avg) }));
    const wrap = h('div', 'chart-wrap'); wrap.appendChild(s); box.appendChild(wrap);
    box.appendChild(h('p', 'muted pc-note', 'Bars are games in date order, labelled by round: blue a win, red a loss. The line is the ' +
      'average of the last 5 games' + (n < 5 ? ' (from 5 games on)' : '') + '; the dashed line is his average, ' +
      (k === 'min' ? clock(avg) : f1(avg)) + '.'));
    return box;
  }

  // ---------------------------------------------------------------- game log
  function gameLog(rows) {
    const box = h('section', 'pc-sec');
    box.appendChild(h('h3', '', 'Game log'));
    const wrap = h('div', 'table-wrap');
    const t = h('table', 'pc-log');
    const cols = ['Date', 'Rd', 'Opponent', 'Result', 'MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'TOV', '2P', '3P', 'FT', 'PIR', '+/−'];
    const hr = t.createTHead().insertRow();
    cols.forEach(function (c, i) { const th = h('th', i > 3 ? 'num' : '', c); th.scope = 'col'; hr.appendChild(th); });
    const body = t.createTBody();
    rows.slice().reverse().forEach(function (r) {
      const g = D.games[r[C.g]];
      const own = r[C.home] ? g[3] : g[4], opp = r[C.home] ? g[4] : g[3];
      const tr = body.insertRow();
      const cells = [g[0].slice(5), String(r[C.round]), (r[C.home] ? 'vs ' : 'at ') + tshort(r[C.home] ? g[2] : g[1]),
        (r[C.won] ? 'W ' : 'L ') + own + '–' + opp, clock(r[C.min]), r[C.pts], r[C.oreb] + r[C.dreb], r[C.ast], r[C.stl], r[C.blk],
        r[C.tov], r[C.fg2m] + '/' + r[C.fg2a], r[C.fg3m] + '/' + r[C.fg3a], r[C.ftm] + '/' + r[C.fta], r[C.pir], sgn(r[C.pm], 0)];
      cells.forEach(function (c, i) {
        const td = tr.insertCell(); td.textContent = String(c);
        if (i > 3) td.className = 'num';
        if (i === 3) td.className = r[C.won] ? 'up' : 'down';
      });
      if (r[C.start]) tr.cells[4].title = 'Started';
    });
    wrap.appendChild(t); box.appendChild(wrap);
    return box;
  }

  // ---------------------------------------------------------------- shot chart
  const ZONES = [
    ['ra', 'Restricted area', 0, 45], ['paint', 'Paint', 0, 290],
    ['mbl', 'Mid-range, left baseline', -450, 20], ['mbr', 'Mid-range, right baseline', 450, 20],
    ['mwl', 'Mid-range, left wing', -390, 330], ['mwr', 'Mid-range, right wing', 390, 330],
    ['mt', 'Mid-range, top', 0, 560],
    ['c3l', 'Corner 3, left', -660, 60], ['c3r', 'Corner 3, right', 660, 60],
    ['w3l', 'Above the break 3, left', -560, 640], ['w3r', 'Above the break 3, right', 560, 640],
    ['t3', 'Above the break 3, top', 0, 850],
  ];
  function zoneOf(x, y, v) {  // same zones as the shot chart page (assets/shots.js)
    const a = Math.abs(Math.atan2(x, y) * 180 / Math.PI);
    if (v === 3) {
      if (y <= 141.5 && Math.abs(x) >= 560) return x < 0 ? 7 : 8;
      return a <= 22.5 ? 11 : x < 0 ? 9 : 10;
    }
    if (Math.hypot(x, y) <= 125) return 0;
    if (Math.abs(x) <= 245 && y <= 422.5) return 1;
    if (y <= 141.5) return x < 0 ? 2 : 3;
    return a <= 22.5 ? 6 : x < 0 ? 4 : 5;
  }
  function heat(diff) {
    if (isNaN(diff)) return 'c0';
    return diff <= -6 ? 'cm2' : diff <= -2 ? 'cm1' : diff < 2 ? 'c0' : diff < 6 ? 'cp1' : 'cp2';
  }
  let shotState = 'idle';  // idle -> loading -> ready / failed
  const waiting = [];
  function loadShots(done) {
    if (window.EL_SHOT_DATA) { done(); return; }
    waiting.push(done);
    if (shotState === 'loading') return;
    shotState = 'loading';
    const sc = document.createElement('script');
    sc.src = 'data/shots.js';
    sc.onload = function () { shotState = 'ready'; waiting.splice(0).forEach(function (f) { f(); }); };
    sc.onerror = function () { shotState = 'failed'; waiting.splice(0).forEach(function (f) { f(); }); };
    document.head.appendChild(sc);
  }
  function shotsBox() {
    const box = h('section', 'pc-sec');
    const top = h('div', 'pc-sec-head');
    top.appendChild(h('h3', '', 'Shot chart'));
    const seg = h('div', 'seg'); seg.setAttribute('role', 'group'); seg.setAttribute('aria-label', 'Shot chart view');
    [['zones', 'Zones'], ['dots', 'Every shot']].forEach(function (v) {
      const b = h('button', '', v[1]); b.type = 'button'; b.setAttribute('aria-pressed', String(state.shots === v[0]));
      b.addEventListener('click', function () { state.shots = v[0]; box.replaceWith(shotsBox()); });
      seg.appendChild(b);
    });
    top.appendChild(seg);
    box.appendChild(top);
    const body = h('div', 'pc-court', 'Loading shots…');
    box.appendChild(body);
    const p = state.p, phase = state.phase;
    loadShots(function () {
      if (state.p !== p || state.phase !== phase) return;
      drawShots(body);
    });
    return box;
  }
  function drawShots(body) {
    const SD = window.EL_SHOT_DATA;
    body.textContent = '';
    if (!SD) { body.textContent = 'The shot data could not be loaded.'; return; }
    const S = SD.cols, N = S.x.length;
    const sp = SD.ids ? SD.ids.indexOf(D.ids[state.p]) : SD.players.indexOf(D.players[state.p]);
    const code = D.phases[state.phase][0];
    const sph = SD.phases.findIndex(function (x) { return x[0] === code; });
    const z = ZONES.map(function () { return { a: 0, m: 0 }; }), lg = ZONES.map(function () { return { a: 0, m: 0 }; });
    const mine = [];
    let a = 0, m = 0;
    for (let i = 0; i < N; i++) {
      if (S.ph[i] !== sph) continue;
      const k = zoneOf(S.x[i], S.y[i], S.v[i]);
      lg[k].a++; if (S.m[i]) lg[k].m++;
      if (S.p[i] !== sp) continue;
      z[k].a++; a++; if (S.m[i]) { z[k].m++; m++; }
      mine.push(i);
    }
    if (!mine.length) { body.textContent = 'No shots with court positions.'; return; }
    const s = el('svg', { class: 'chart court', viewBox: '0 0 1520 1180', role: 'img', 'aria-label': D.players[state.p] + ' shot chart' });
    const g = el('g', { transform: 'translate(760,170)' });
    s.appendChild(g);
    const lines = el('g', { class: 'court-lines' });
    [['path', { d: 'M -750 1005 L -750 -157.5 L 750 -157.5 L 750 1005' }],
      ['rect', { x: -245, y: -157.5, width: 490, height: 580 }],
      ['circle', { cx: 0, cy: 422.5, r: 180 }],
      ['path', { d: 'M -125 -37.5 L -125 0 A 125 125 0 0 0 125 0 L 125 -37.5' }],
      ['path', { d: 'M -660 -157.5 L -660 141.5 A 675 675 0 0 0 660 141.5 L 660 -157.5' }],
      ['line', { x1: -90, x2: 90, y1: -37.5, y2: -37.5 }],
      ['circle', { cx: 0, cy: 0, r: 22.5 }]].forEach(function (d) { lines.appendChild(el(d[0], d[1])); });
    const pct = function (x) { return x.a ? 100 * x.m / x.a : NaN; };
    if (state.shots === 'dots') {
      g.appendChild(lines);
      mine.forEach(function (i) {
        if (S.y[i] > 1000) return;
        g.appendChild(el('circle', { class: 'shot ' + (S.m[i] ? 'made' : 'miss'), cx: S.x[i], cy: S.y[i], r: 14 }));
      });
    } else {
      g.appendChild(lines);
      ZONES.forEach(function (zz, k) {
        if (!z[k].a) return;
        const diff = pct(z[k]) - pct(lg[k]);
        const mk = el('g', { class: 'mark', tabindex: '0', 'data-tip': zz[1] + ': ' + z[k].m + '/' + z[k].a + ', FG ' + f1(pct(z[k])) +
          '% (league ' + f1(pct(lg[k])) + '%)' });
        mk.appendChild(el('rect', { class: 'zone-badge ' + heat(diff), x: zz[2] - 84, y: zz[3] - 50, width: 168, height: 100, rx: 18 }));
        mk.appendChild(el('text', { class: 'zone-pct', x: zz[2], y: zz[3] - 4, 'text-anchor': 'middle' }, f1(pct(z[k]), 0) + '%'));
        mk.appendChild(el('text', { class: 'zone-n', x: zz[2], y: zz[3] + 34, 'text-anchor': 'middle' }, z[k].m + '/' + z[k].a));
        g.appendChild(mk);
      });
    }
    body.appendChild(s);
    const legend = h('div', 'legend');
    const items = state.shots === 'dots' ? [['sw dotsw made', 'Made'], ['sw dotsw miss', 'Missed']]
      : [['sw heat cm2', '6+ worse'], ['sw heat cm1', '2–6 worse'], ['sw heat c0', 'within 2'], ['sw heat cp1', '2–6 better'], ['sw heat cp2', '6+ better']];
    if (state.shots !== 'dots') legend.appendChild(h('span', '', 'FG% vs league:'));
    items.forEach(function (it) { const sp2 = h('span'); sp2.appendChild(h('i', it[0])); sp2.appendChild(document.createTextNode(it[1])); legend.appendChild(sp2); });
    body.appendChild(legend);
    body.appendChild(h('p', 'muted pc-note', a + ' field goal attempts, ' + f1(100 * m / a) + '% made. Free throws are not shown.'));
  }

  // ---------------------------------------------------------------- wiring
  document.addEventListener('click', function (e) {
    const t = e.target.closest ? e.target.closest('.plink, .plink-svg') : null;
    if (!t) return;
    e.preventDefault();
    open(+t.getAttribute('data-p'));
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter') return;
    const t = e.target.closest ? e.target.closest('.plink-svg') : null;
    if (t) { e.preventDefault(); open(+t.getAttribute('data-p')); }
  });
  // a shared link to a card (#player-P012345) opens it, also when the hash changes on an open page (site search)
  function fromHash() {
    if (location.hash.indexOf('#player-') !== 0 || !D.ids) return;
    const p = D.ids.indexOf(decodeURIComponent(location.hash.slice(8)));
    if (p >= 0) open(p);
  }
  fromHash();
  window.addEventListener('hashchange', fromHash);
})();

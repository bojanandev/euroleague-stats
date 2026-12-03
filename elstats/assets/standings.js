// Standings page: official table by round, computed home / away / last-N tables, race chart.
// Data comes from <script id="standings-data">, written by elstats/standings.py.
(function () {
  'use strict';
  const D = JSON.parse(document.getElementById('standings-data').textContent);
  const $ = function (id) { return document.getElementById(id); };
  const NS = 'http://www.w3.org/2000/svg';
  const short = function (t) { return (D.teams[t] || {}).short || t; };
  const PO = D.zones[0], PI = D.zones[1];
  const rounds = Array.from(new Set(D.table.map(function (r) { return r[0]; }))).sort(function (a, b) { return a - b; });
  const last = rounds[rounds.length - 1];
  const state = { round: last, view: 'official', sort: null, desc: false, follow: '' };

  function official(n) {  // [team, pos, w, l, pf, pa, home, away, last10, last5]
    return D.table.filter(function (r) { return r[0] === n; }).map(function (r) {
      return { t: r[1], pos: r[2], w: r[3], l: r[4], pf: r[5], pa: r[6], home: r[7], away: r[8], l10: r[9], l5: r[10] };
    });
  }
  // one entry per team per played game, in date order
  function results(maxRound, minRound) {
    const out = [];
    D.games.forEach(function (g) {
      if (g[0] > maxRound || g[0] < (minRound || 1)) return;
      out.push({ t: g[1], o: g[2], home: true, pf: g[3], pa: g[4], won: g[3] > g[4], r: g[0] });
      out.push({ t: g[2], o: g[1], home: false, pf: g[4], pa: g[3], won: g[4] > g[3], r: g[0] });
    });
    return out;
  }
  function streak(team, n) {
    const res = results(n).filter(function (x) { return x.t === team; });
    if (!res.length) return '';
    const w = res[res.length - 1].won;
    let k = 0;
    for (let i = res.length - 1; i >= 0 && res[i].won === w; i--) k++;
    return (w ? 'W' : 'L') + k;
  }
  // strength of schedule: average win% (after round n) of the opponents still to play after
  // round n, in schedule order: all of them (SoS), and the next 5 and 10 (SoS5, SoS10)
  function scheduleAhead(n, pct) {
    const opp = {};
    const add = function (t, o, r, d) { (opp[t] = opp[t] || []).push([r, d, pct[o]]); };
    D.games.forEach(function (g) { if (g[0] > n) { add(g[1], g[2], g[0], g[5]); add(g[2], g[1], g[0], g[5]); } });
    D.ahead.forEach(function (g) { if (g[0] > n) { add(g[1], g[2], g[0], g[3]); add(g[2], g[1], g[0], g[3]); } });
    const avg = function (list) {
      const v = list.map(function (x) { return x[2]; }).filter(function (x) { return x !== undefined; });
      return v.length ? v.reduce(function (a, b) { return a + b; }, 0) / v.length : NaN;
    };
    const out = {};
    Object.keys(opp).forEach(function (t) {
      const list = opp[t].sort(function (a, b) { return a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0); });
      out[t] = { all: avg(list), s5: avg(list.slice(0, 5)), s10: avg(list.slice(0, 10)), n: list.length,
        next: list.slice(0, 5).length };
    });
    return out;
  }
  function computed(n, view) {
    let res;
    if (view === 'last5' || view === 'last10') res = results(n, n - (view === 'last5' ? 5 : 10) + 1);
    else res = results(n).filter(function (x) { return x.home === (view === 'home'); });
    const by = {};
    Object.keys(D.teams).forEach(function (t) { by[t] = { t: t, w: 0, l: 0, pf: 0, pa: 0 }; });
    res.forEach(function (x) {
      const s = by[x.t] = by[x.t] || { t: x.t, w: 0, l: 0, pf: 0, pa: 0 };
      if (x.won) s.w++; else s.l++;
      s.pf += x.pf; s.pa += x.pa;
    });
    const rows = Object.keys(by).map(function (k) { return by[k]; });
    rows.sort(function (a, b) { return (b.w - a.w) || ((b.pf - b.pa) - (a.pf - a.pa)) || short(a.t).localeCompare(short(b.t)); });
    rows.forEach(function (r, i) { r.pos = i + 1; });
    return rows;
  }

  // ---------------------------------------------------------------- table
  const signed = function (v) { return v > 0 ? '+' + v : String(v).replace('-', '−'); };
  const pct = function (w, g) { return g ? (w / g).toFixed(3).replace(/^0/, '') : '–'; };
  function form(s) {
    const span = document.createElement('span'); span.className = 'form';
    s.split('').forEach(function (c) {
      const i = document.createElement('i'); i.className = 'res ' + (c === 'W' ? 'w' : 'l'); i.textContent = c;
      span.appendChild(i);
    });
    return span;
  }
  function renderTable() {
    const n = state.round, off = state.view === 'official';
    const rows = off ? official(n) : computed(n, state.view);
    const prev = {};
    if (off) official(n - 1).forEach(function (r) { prev[r.t] = r.pos; });
    const winPct = {};
    official(n).forEach(function (r) { winPct[r.t] = (r.w + r.l) ? r.w / (r.w + r.l) : 0.5; });
    const sched = scheduleAhead(n, winPct);
    const lead = rows.reduce(function (a, r) { return r.pos === 1 ? r : a; }, rows[0]);
    rows.forEach(function (r) {
      r.g = r.w + r.l; r.diff = r.pf - r.pa; r.pct = r.g ? r.w / r.g : 0;
      r.gb = lead ? ((lead.w - r.w) + (r.l - lead.l)) / 2 : 0;
      r.move = prev[r.t] ? prev[r.t] - r.pos : 0;
      r.streak = off ? streak(r.t, n) : '';
      const sc = sched[r.t] || {};
      r.sos = sc.all; r.sos5 = sc.s5; r.sos10 = sc.s10; r.left = sc.n || 0;
    });
    // [key, label, text, sortValue, title]
    let cols = [
      ['pos', '#', null, function (r) { return r.pos; }],
      off ? ['move', '±', null, function (r) { return r.move; }, 'Places moved since the previous round'] : null,
      ['t', 'Team', function (r) { return short(r.t); }, function (r) { return short(r.t); }],
      ['g', 'GP', function (r) { return r.g; }, function (r) { return r.g; }],
      ['w', 'W', function (r) { return r.w; }, function (r) { return r.w; }],
      ['l', 'L', function (r) { return r.l; }, function (r) { return r.l; }],
      ['pct', 'Win%', function (r) { return pct(r.w, r.g); }, function (r) { return r.pct; }],
      ['gb', 'GB', function (r) { return r.gb ? r.gb.toFixed(1).replace('.0', '') : '–'; }, function (r) { return r.gb; }, 'Games behind the leader'],
      ['pf', 'PF', function (r) { return r.pf; }, function (r) { return r.pf; }, 'Points for'],
      ['pa', 'PA', function (r) { return r.pa; }, function (r) { return r.pa; }, 'Points against'],
      ['diff', '+/−', function (r) { return signed(r.diff); }, function (r) { return r.diff; }],
    ];
    const anyLeft = rows.some(function (r) { return r.left; });
    if (off) {
      cols.push(
        ['home', 'Home', function (r) { return r.home.replace('-', '–'); }, function (r) { return parseInt(r.home, 10); }],
        ['away', 'Away', function (r) { return r.away.replace('-', '–'); }, function (r) { return parseInt(r.away, 10); }],
        ['l10', 'Last 10', function (r) { return r.l10.replace('-', '–'); }, function (r) { return parseInt(r.l10, 10); }],
        ['l5', 'Last 5', 'form', function (r) { return (r.l5.match(/W/g) || []).length; }],
        ['streak', 'Streak', function (r) { return r.streak; }, function (r) { return (r.streak[0] === 'W' ? 1 : -1) * parseInt(r.streak.slice(1) || '0', 10); }],
        ['sos', 'SoS', function (r) { return r.left ? pct(r.sos, 1) : '–'; }, function (r) { return r.left ? r.sos : -1; },
          'Strength of schedule: average win% of all remaining opponents'],
        ['sos5', 'SoS5', function (r) { return r.left ? pct(r.sos5, 1) : '–'; }, function (r) { return r.left ? r.sos5 : -1; },
          'Strength of schedule over the next 5 games: average win% of those opponents'],
        ['sos10', 'SoS10', function (r) { return r.left ? pct(r.sos10, 1) : '–'; }, function (r) { return r.left ? r.sos10 : -1; },
          'Strength of schedule over the next 10 games: average win% of those opponents']);
    }
    cols = cols.filter(function (c) { return c && (!/^sos/.test(c[0]) || anyLeft); });
    const nameCol = cols.findIndex(function (c) { return c[0] === 't'; });
    if (!cols.some(function (c) { return c[0] === state.sort; })) { state.sort = 'pos'; state.desc = false; }
    const sc = cols.find(function (c) { return c[0] === state.sort; });
    rows.sort(function (a, b) {
      const x = sc[3](a), y = sc[3](b);
      const c = typeof x === 'string' ? x.localeCompare(y) : x - y;
      return (state.desc ? -c : c) || a.pos - b.pos;
    });

    const t = $('st-table');
    t.textContent = '';
    const head = t.createTHead().insertRow();
    cols.forEach(function (c, i) {
      const th = document.createElement('th');
      th.textContent = c[1]; th.scope = 'col'; th.tabIndex = 0;
      if (i !== nameCol) th.className = 'num';
      if (c[4]) th.title = c[4];
      if (/^sos/.test(c[0])) th.classList.add('keepcase');
      if (c[0] === state.sort) th.setAttribute('aria-sort', state.desc ? 'descending' : 'ascending');
      const go = function () {
        if (state.sort === c[0]) state.desc = !state.desc;
        else { state.sort = c[0]; state.desc = !/^(pos|t|l|gb|pa|sos|sos5|sos10)$/.test(c[0]); }
        renderTable();
      };
      th.addEventListener('click', go);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      head.appendChild(th);
    });
    const body = t.createTBody();
    rows.forEach(function (r) {
      const tr = body.insertRow();
      cols.forEach(function (c, i) {
        const td = tr.insertCell();
        if (c[0] === 'pos') {
          td.className = 'num';
          const s = document.createElement('span');
          s.className = 'pos' + (r.pos <= PO ? ' z-po' : r.pos <= PI ? ' z-pi' : '');
          s.textContent = r.pos;
          td.appendChild(s);
          return;
        }
        if (c[0] === 'move') {
          td.className = 'num';
          if (r.move) {
            const m = document.createElement('span');
            m.className = r.move > 0 ? 'up' : 'down';
            m.textContent = (r.move > 0 ? '▲' : '▼') + Math.abs(r.move);
            td.appendChild(m);
          }
          return;
        }
        if (i !== nameCol) td.className = 'num';
        if (c[2] === 'form') { td.appendChild(form(r.l5)); return; }
        td.textContent = c[2](r);
        if (c[0] === 't') td.title = (D.teams[r.t] || {}).name || r.t;
        if (/^sos/.test(c[0]) && r.left) {
          const k = c[0] === 'sos' ? r.left : Math.min(r.left, c[0] === 'sos5' ? 5 : 10);
          td.title = k + (k === 1 ? ' game' : ' games') + (c[0] === 'sos' ? ' left' : '');
        }
      });
    });
    const views = { official: 'Official standings after round ' + n + ', with movement since the previous round.',
      home: 'Home games only, through round ' + n + '.', away: 'Away games only, through round ' + n + '.',
      last5: 'Rounds ' + Math.max(1, n - 4) + '–' + n + ' only.', last10: 'Rounds ' + Math.max(1, n - 9) + '–' + n + ' only.' };
    $('table-note').textContent = views[state.view] + (off ? '' : ' Ranked by wins, then point difference.') + ' Click a column to sort.';
  }

  // ---------------------------------------------------------------- race chart
  function el(tag, attrs, text) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function renderRace() {
    const teams = Object.keys(D.teams), nT = teams.length;
    const w = 720, ml = 30, mr = 130, mt = 10, mb = 34, rowH = 20, h = mt + mb + rowH * (nT - 1);
    const n0 = rounds[0], n1 = last;
    const sx = function (r) { return ml + (n1 === n0 ? 0.5 : (r - n0) / (n1 - n0)) * (w - ml - mr); };
    const sy = function (p) { return mt + (p - 1) * rowH; };
    const pos = {};  // team -> round -> row
    D.table.forEach(function (r) { (pos[r[1]] = pos[r[1]] || {})[r[0]] = r; });
    let follow;
    if (state.follow) follow = [state.follow];
    else follow = official(state.round).filter(function (r) { return r.pos <= 4; }).map(function (r) { return r.t; });
    const s = el('svg', { class: 'chart race', viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': 'Position by round' });
    s.appendChild(el('rect', { class: 'band po', x: ml - 8, y: sy(1) - rowH / 2, width: w - ml - mr + 16, height: rowH * PO }));
    s.appendChild(el('rect', { class: 'band pi', x: ml - 8, y: sy(PO + 1) - rowH / 2, width: w - ml - mr + 16, height: rowH * (PI - PO) }));
    for (let p = 1; p <= nT; p++) s.appendChild(el('text', { class: 'tick', x: ml - 12, y: sy(p), 'text-anchor': 'end', dy: '0.32em' }, p));
    const step = rounds.length > 20 ? 5 : rounds.length > 10 ? 2 : 1;
    rounds.forEach(function (r) {
      if ((r - n0) % step && r !== n1) return;
      s.appendChild(el('text', { class: 'tick', x: sx(r), y: h - mb + 22, 'text-anchor': 'middle' }, r));
    });
    s.appendChild(el('text', { class: 'axis-label', x: (ml + w - mr) / 2, y: h - 2, 'text-anchor': 'middle' }, 'Round'));
    s.appendChild(el('line', { class: 'ref', x1: sx(state.round), x2: sx(state.round), y1: mt - 8, y2: h - mb + 8 }));
    const order = teams.filter(function (t) { return follow.indexOf(t) < 0; }).concat(follow);
    order.forEach(function (t) {
      const hi = follow.indexOf(t) >= 0;
      const g = el('g', { class: 'line' + (hi ? ' hi' : '') });
      const pts = rounds.filter(function (r) { return pos[t] && pos[t][r]; });
      g.appendChild(el('polyline', { class: 'track', points: pts.map(function (r) { return sx(r) + ',' + sy(pos[t][r][2]); }).join(' ') }));
      pts.forEach(function (r) {
        const row = pos[t][r];
        const m = el('g', { class: 'mark', tabindex: '0', 'data-tip': short(t) + ' after round ' + r + ': ' + row[2] +
          (row[2] === 1 ? 'st' : row[2] === 2 ? 'nd' : row[2] === 3 ? 'rd' : 'th') + ', ' + row[3] + '–' + row[4] });
        m.appendChild(el('circle', { class: 'hit', cx: sx(r), cy: sy(row[2]), r: 8 }));
        m.appendChild(el('circle', { class: 'dot', cx: sx(r), cy: sy(row[2]), r: hi ? 4 : 2.5 }));
        g.appendChild(m);
      });
      const end = pts[pts.length - 1];
      if (end !== undefined) {
        g.appendChild(el('text', { class: 'name' + (hi ? ' strong' : ''), x: sx(end) + 10, y: sy(pos[t][end][2]), dy: '0.32em' },
          short(t)));
      }
      g.addEventListener('click', function () { state.follow = t; $('r-team').value = t; renderRace(); });
      s.appendChild(g);
    });
    const box = $('race-chart');
    box.textContent = '';
    const wrap = document.createElement('div'); wrap.className = 'chart-wrap';
    wrap.appendChild(s);
    box.appendChild(wrap);
  }

  // ---------------------------------------------------------------- controls
  const rsel = $('f-round');
  rounds.slice().reverse().forEach(function (r) {
    const o = document.createElement('option'); o.value = r; o.textContent = r + (r === last ? ' (latest)' : '');
    rsel.appendChild(o);
  });
  rsel.addEventListener('change', function () { state.round = +rsel.value; renderTable(); renderRace(); });
  $('season-pick').addEventListener('change', function (e) { window.location.href = e.target.value; });
  document.querySelectorAll('[data-view]').forEach(function (b) {
    b.addEventListener('click', function () {
      state.view = b.getAttribute('data-view');
      document.querySelectorAll('[data-view]').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)); });
      renderTable();
    });
  });
  const tsel = $('r-team');
  Object.keys(D.teams).sort(function (a, b) { return short(a).localeCompare(short(b)); }).forEach(function (t) {
    const o = document.createElement('option'); o.value = t; o.textContent = short(t); tsel.appendChild(o);
  });
  tsel.addEventListener('change', function () { state.follow = tsel.value; renderRace(); });

  if (!rounds.length) { $('table-note').textContent = 'No standings yet.'; return; }
  renderTable();
  renderRace();
})();

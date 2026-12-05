// Shot chart page: half court with hot spots, zones or every shot, filtered by team and more.
// Data comes from <script id="shot-data">, written by elstats/shots.py (coordinates in cm,
// basket at 0,0, y towards half court).
(function () {
  'use strict';
  // season pages embed their shots; team pages load the season's shared data file (data/shots.js)
  const D = window.EL_SHOT_DATA || JSON.parse(document.getElementById('shot-data').textContent);
  // a team page fixes the team (<main data-team="CODE">); its Team filter stays hidden
  const FIXED = (document.querySelector('main[data-team]') || { dataset: {} }).dataset.team;
  const S = D.cols, N = S.x.length;
  const NS = 'http://www.w3.org/2000/svg';
  const $ = function (id) { return document.getElementById(id); };
  const tname = function (i) { return D.teams[i] ? D.teams[i][1] : ''; };
  const state = { team: -1, side: 'off', player: -1, phase: D.phases.findIndex(function (p) { return p[0] === 'RS'; }),
    split: 'all', type: 0, ctx: 0, view: 'hex' };

  // ---------------------------------------------------------------- zones
  const ZONES = [
    ['ra', 'Restricted area', 0, 45], ['paint', 'Paint', 0, 290],
    ['mbl', 'Mid-range, left baseline', -450, 20], ['mbr', 'Mid-range, right baseline', 450, 20],
    ['mwl', 'Mid-range, left wing', -390, 330], ['mwr', 'Mid-range, right wing', 390, 330],
    ['mt', 'Mid-range, top', 0, 560],
    ['c3l', 'Corner 3, left', -660, 60], ['c3r', 'Corner 3, right', 660, 60],
    ['w3l', 'Above the break 3, left', -560, 640], ['w3r', 'Above the break 3, right', 560, 640],
    ['t3', 'Above the break 3, top', 0, 850],
  ];
  const ZI = {};
  ZONES.forEach(function (z, i) { ZI[z[0]] = i; });
  function zoneOf(i) {
    const x = S.x[i], y = S.y[i];
    const a = Math.abs(Math.atan2(x, y) * 180 / Math.PI);
    if (S.v[i] === 3) {
      if (y <= 141.5 && Math.abs(x) >= 560) return x < 0 ? 'c3l' : 'c3r';
      return a <= 22.5 ? 't3' : x < 0 ? 'w3l' : 'w3r';
    }
    if (Math.hypot(x, y) <= 125) return 'ra';
    if (Math.abs(x) <= 245 && y <= 422.5) return 'paint';
    if (y <= 141.5) return x < 0 ? 'mbl' : 'mbr';
    return a <= 22.5 ? 'mt' : x < 0 ? 'mwl' : 'mwr';
  }
  const Z = new Int8Array(N);
  for (let i = 0; i < N; i++) Z[i] = ZI[zoneOf(i)];

  // ---------------------------------------------------------------- filtering
  function lastGames(n) {  // team -> set of its last n games (by date order)
    const by = {};
    for (let i = 0; i < N; i++) {
      [S.t[i], S.o[i]].forEach(function (t) { if (t >= 0) (by[t] = by[t] || {})[S.g[i]] = 1; });
    }
    const out = {};
    Object.keys(by).forEach(function (t) {
      const gs = Object.keys(by[t]).map(Number).sort(function (a, b) { return a - b; }).slice(-n);
      out[t] = {}; gs.forEach(function (g) { out[t][g] = 1; });
    });
    return out;
  }
  const LAST = { last5: lastGames(5), last10: lastGames(10) };
  // shots that pass the filters shared with the league comparison
  function common(i) {
    if (state.phase >= 0 && S.ph[i] !== state.phase) return false;
    if (state.type && S.v[i] !== state.type) return false;
    if (state.ctx && !(S.f[i] & state.ctx)) return false;
    return true;
  }
  function selected(i) {
    const def = state.side === 'def';
    if (state.team >= 0 && (def ? S.o[i] : S.t[i]) !== state.team) return false;
    if (!def && state.player >= 0 && S.p[i] !== state.player) return false;
    const home = def ? 1 - S.h[i] : S.h[i];  // the selected team's venue
    if (state.split === 'home' && !home) return false;
    if (state.split === 'away' && home) return false;
    if (state.split === 'last5' || state.split === 'last10') {
      const team = state.team >= 0 ? state.team : S.t[i];
      if (!(LAST[state.split][team] || {})[S.g[i]]) return false;
    }
    return true;
  }
  function tally(idx) {
    const z = ZONES.map(function () { return { a: 0, m: 0, pts: 0 }; });
    let a = 0, m = 0, pts = 0, m3 = 0, a3 = 0;
    idx.forEach(function (i) {
      const s = z[Z[i]];
      s.a++; a++;
      if (S.m[i]) { s.m++; m++; s.pts += S.v[i]; pts += S.v[i]; if (S.v[i] === 3) m3++; }
      if (S.v[i] === 3) a3++;
    });
    return { z: z, a: a, m: m, pts: pts, m3: m3, a3: a3 };
  }

  // ---------------------------------------------------------------- formatting
  const pct = function (m, a) { return a ? 100 * m / a : NaN; };
  const f1 = function (v, d) { return isNaN(v) ? '–' : v.toFixed(d === undefined ? 1 : d).replace('-', '−'); };
  const sgn = function (v) { return isNaN(v) ? '–' : (v > 0 ? '+' : '') + f1(v); };
  function heat(diff) {  // FG% points vs league -> colour class
    if (isNaN(diff)) return 'c0';
    return diff <= -6 ? 'cm2' : diff <= -2 ? 'cm1' : diff < 2 ? 'c0' : diff < 6 ? 'cp1' : 'cp2';
  }

  // ---------------------------------------------------------------- court
  function el(tag, attrs, text) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function court() {
    const s = el('svg', { class: 'chart court', viewBox: '0 0 1520 1180', role: 'img', 'aria-label': 'Half court shot chart' });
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
    g.appendChild(lines);
    return { svg: s, g: g };
  }

  const HR = 48, SQ = Math.sqrt(3);
  function hexOf(i) {  // axial hex coordinates of a shot's location
    const qf = (SQ / 3 * S.x[i] - S.y[i] / 3) / HR, rf = (2 / 3 * S.y[i]) / HR;
    let q = Math.round(qf), r = Math.round(rf);
    const sf = -qf - rf, s = Math.round(sf);
    const dq = Math.abs(q - qf), dr = Math.abs(r - rf), ds = Math.abs(s - sf);
    if (dq > dr && dq > ds) q = -r - s; else if (dr > ds) r = -q - s;
    return [q, r];
  }
  function isSel(kind, key) { return state.sel && state.sel.kind === kind && state.sel.key === key; }
  function clickable(m, sel) {
    m.addEventListener('click', function () { select(sel); });
    m.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(sel); } });
    m.classList.add('pick');
  }
  function drawHex(g, idx, league) {
    const R = HR;
    const bins = {};
    idx.forEach(function (i) {
      const h = hexOf(i), q = h[0], r = h[1];
      const k = q + ',' + r;
      const b = bins[k] || (bins[k] = { q: q, r: r, a: 0, m: 0, exp: 0, k: k });
      b.a++; b.m += S.m[i]; b.exp += league[Z[i]];
    });
    const list = Object.keys(bins).map(function (k) { return bins[k]; });
    const minN = idx.length > 4000 ? 8 : idx.length > 800 ? 3 : 2;
    const shown = list.filter(function (b) { return b.a >= minN; });
    const counts = shown.map(function (b) { return b.a; }).sort(function (a, b) { return a - b; });
    const cap = counts.length ? counts[Math.floor(counts.length * 0.9)] || counts[counts.length - 1] : 1;
    shown.sort(function (a, b) { return a.a - b.a; }).forEach(function (b) {
      const cx = R * SQ * (b.q + b.r / 2), cy = R * 1.5 * b.r;
      if (cy > 1000 || Math.abs(cx) > 750) return;
      const size = R * (0.35 + 0.62 * Math.sqrt(Math.min(1, b.a / cap)));
      const pts = [];
      for (let k = 0; k < 6; k++) {
        const ang = Math.PI / 180 * (60 * k - 30);
        pts.push((cx + size * Math.cos(ang)).toFixed(1) + ',' + (cy + size * Math.sin(ang)).toFixed(1));
      }
      const fg = pct(b.m, b.a), exp = 100 * b.exp / b.a, diff = fg - exp;
      const m = el('g', { class: 'mark', tabindex: '0', 'data-tip': b.a + ' shots here · ' + b.m + ' made · FG ' + f1(fg) +
        '% vs ' + f1(exp) + '% for the league from the same zones (' + sgn(diff) + ')' });
      m.appendChild(el('polygon', { class: 'hex ' + heat(diff) + (isSel('hex', b.k) ? ' sel' : ''), points: pts.join(' ') }));
      clickable(m, { kind: 'hex', key: b.k });
      g.appendChild(m);
    });
    $('legend').innerHTML = '';
    legend([['cm2', '6+ pts worse'], ['cm1', '2–6 worse'], ['c0', 'within 2'], ['cp1', '2–6 better'], ['cp2', '6+ better']],
      'FG% vs league from the same zones:');
    $('caption').textContent = 'Each hexagon covers about a metre of court. Bigger hexagons mean more shots from that spot; ' +
      'spots with fewer than ' + minN + ' shots are left out. Hover a hexagon for its numbers; click it to list the players who shot from there.';
  }
  function drawZones(g, t, lg) {
    ZONES.forEach(function (z, k) {
      const s = t.z[k], l = lg.z[k];
      if (!s.a) return;
      const fg = pct(s.m, s.a), diff = fg - pct(l.m, l.a);
      const m = el('g', { class: 'mark', tabindex: '0', 'data-tip': z[1] + ': ' + s.m + '/' + s.a + ', FG ' + f1(fg) + '% (league ' +
        f1(pct(l.m, l.a)) + '%) · ' + f1(pct(s.a, t.a)) + '% of shots (league ' + f1(pct(l.a, lg.a)) + '%)' });
      m.appendChild(el('rect', { class: 'zone-badge ' + heat(diff) + (isSel('zone', k) ? ' sel' : ''), x: z[2] - 84, y: z[3] - 50, width: 168, height: 100, rx: 18 }));
      m.appendChild(el('text', { class: 'zone-pct', x: z[2], y: z[3] - 4, 'text-anchor': 'middle' }, f1(fg) + '%'));
      m.appendChild(el('text', { class: 'zone-n', x: z[2], y: z[3] + 34, 'text-anchor': 'middle' }, s.m + '/' + s.a));
      clickable(m, { kind: 'zone', key: k });
      g.appendChild(m);
    });
    legend([['cm2', '6+ pts worse'], ['cm1', '2–6 worse'], ['c0', 'within 2'], ['cp1', '2–6 better'], ['cp2', '6+ better']],
      'FG% vs league in the zone:');
    $('caption').textContent = 'Each badge shows FG% and made/attempted in that zone. Hover for the league numbers; click a zone to list its shooters.';
  }
  function drawDots(g, idx) {
    const tips = idx.length <= 2500;
    idx.forEach(function (i) {
      if (S.y[i] > 1000) return;
      const attrs = { class: 'shot ' + (S.m[i] ? 'made' : 'miss'), cx: S.x[i], cy: S.y[i], r: 9 };
      if (tips) {
        const m = el('g', { class: 'mark', 'data-tip': D.players[S.p[i]] + ' (' + tname(S.t[i]) + '): ' + (S.m[i] ? 'made ' : 'missed ') +
          S.v[i] + ' from ' + f1(Math.hypot(S.x[i], S.y[i]) / 100) + ' m' });
        m.appendChild(el('circle', attrs));
        clickable(m, { kind: 'zone', key: Z[i] });
        g.appendChild(m);
      } else g.appendChild(el('circle', attrs));
    });
    legend([['made', 'Made'], ['miss', 'Missed']], '', true);
    $('caption').textContent = idx.length + ' shots (the few from beyond 10 m are not drawn).' + (tips ? ' Hover a dot for the shooter; click it to list everyone who shot from its zone.' : ' Pick a team or player to see who took each shot.');
  }
  function legend(items, title, dots) {
    const L = $('legend');
    L.textContent = '';
    if (title) { const t = document.createElement('span'); t.textContent = title; L.appendChild(t); }
    items.forEach(function (it) {
      const s = document.createElement('span');
      const sw = document.createElement('i'); sw.className = (dots ? 'sw dotsw ' : 'sw heat ') + it[0];
      s.appendChild(sw); s.appendChild(document.createTextNode(it[1]));
      L.appendChild(s);
    });
  }

  // ---------------------------------------------------------------- render
  function render() {
    const base = [], idx = [];
    for (let i = 0; i < N; i++) {
      if (!common(i)) continue;
      base.push(i);
      if (selected(i)) idx.push(i);
    }
    const lg = tally(base), t = tally(idx);
    const leaguePct = lg.z.map(function (z) { return z.a ? z.m / z.a : 0; });
    last = { idx: idx, league: leaguePct };
    // tiles
    const tiles = [
      ['FGA', String(t.a), state.team >= 0 || state.player >= 0 ? f1(100 * t.a / Math.max(1, lg.a), 1) + '% of league' : ''],
      ['FG%', f1(pct(t.m, t.a)), 'league ' + f1(pct(lg.m, lg.a))],
      ['eFG%', f1(pct(t.m + 0.5 * t.m3, t.a)), 'league ' + f1(pct(lg.m + 0.5 * lg.m3, lg.a))],
      ['Points per shot', f1(t.a ? t.pts / t.a : NaN, 2), 'league ' + f1(lg.a ? lg.pts / lg.a : NaN, 2)],
      ['3PA share', f1(pct(t.a3, t.a)) + '%', 'league ' + f1(pct(lg.a3, lg.a)) + '%'],
      ['At the rim', f1(pct(t.z[0].a, t.a)) + '%', 'league ' + f1(pct(lg.z[0].a, lg.a)) + '%'],
    ];
    const T = $('tiles');
    T.textContent = '';
    tiles.forEach(function (x) {
      const d = document.createElement('div'); d.className = 'tile';
      d.innerHTML = '<div class="tile-label"></div><div class="tile-value"></div><div class="tile-sub"></div>';
      d.children[0].textContent = x[0]; d.children[1].textContent = x[1]; d.children[2].textContent = x[2];
      T.appendChild(d);
    });
    // court
    const c = court();
    const layer = el('g', { class: 'data' });
    c.g.insertBefore(layer, c.g.firstChild);
    if (!idx.length) {
      $('legend').textContent = ''; $('caption').textContent = 'No shots match these filters.';
    } else if (state.view === 'hex') drawHex(layer, idx, leaguePct);
    else if (state.view === 'zones') drawZones(c.g, t, lg);
    else drawDots(layer, idx);
    const box = $('court');
    box.textContent = '';
    box.appendChild(c.svg);
    // zone table, sortable by any column (Zone = court order)
    const tbl = $('zone-table');
    tbl.textContent = '';
    tbl.className = 'tsort';
    const rows = ZONES.map(function (z, k) {
      const s = t.z[k], l = lg.z[k], fg = pct(s.m, s.a), lf = pct(l.m, l.a);
      return { k: k, z: z, s: s, fg: fg, lf: lf, sort: [k, s.a, fg, lf, s.a ? fg - lf : NaN, pct(s.a, t.a), pct(l.a, lg.a)] };
    });
    const col = state.zsort || 0, desc = !!state.zdesc;
    rows.sort(function (a, b) {
      const x = a.sort[col], y = b.sort[col];
      if (isNaN(x) !== isNaN(y)) return isNaN(x) ? 1 : -1;   // empty zones last either way
      return (desc ? y - x : x - y) || a.k - b.k;
    });
    const head = tbl.createTHead().insertRow();
    ['Zone', 'FGM–FGA', 'FG%', 'League FG%', '±', 'Share of shots', 'League share'].forEach(function (h, i) {
      const th = document.createElement('th'); th.textContent = h; th.scope = 'col'; th.tabIndex = 0;
      if (i) th.className = 'num';
      if (i === 0) th.title = 'Court order';
      if (i === 1) th.title = 'Sorts by attempts';
      if (i === col) th.setAttribute('aria-sort', desc ? 'descending' : 'ascending');
      const go = function () {
        if (col === i) state.zdesc = !desc; else { state.zsort = i; state.zdesc = i !== 0; }
        render();
      };
      th.addEventListener('click', go);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      head.appendChild(th);
    });
    const body = tbl.createTBody();
    rows.forEach(function (r) {
      const s = r.s, l = lg.z[r.k], k = r.k;
      const tr = body.insertRow();
      tr.className = 'pick' + (isSel('zone', k) ? ' sel' : '');
      tr.tabIndex = 0;
      tr.title = 'List the players who shot from here';
      tr.addEventListener('click', function () { select({ kind: 'zone', key: k }); });
      tr.addEventListener('keydown', function (e) { if (e.key === 'Enter') select({ kind: 'zone', key: k }); });
      [r.z[1], s.m + '–' + s.a, f1(r.fg), f1(r.lf), s.a ? sgn(r.fg - r.lf) : '–', f1(pct(s.a, t.a)) + '%', f1(pct(l.a, lg.a)) + '%']
        .forEach(function (v, i) {
          const td = tr.insertCell(); td.textContent = v;
          if (i) td.className = 'num';
          if (i === 4 && s.a >= 10) td.className = 'num ' + (r.fg - r.lf >= 2 ? 'up' : r.fg - r.lf <= -2 ? 'down' : '');
        });
    });
    renderPanel();
    summarise();
  }
  // one-line summary of the active filters, shown next to the collapsible's title
  function summarise() {
    const bits = [D.label];
    function pick(id) { const el = $(id); return el.options[el.selectedIndex].text; }
    if (!$('player-wrap').hidden && state.player >= 0) bits.push(D.players[state.player]);
    if (D.phases.length > 1) bits.push(pick('f-phase'));
    bits.push(pick('f-split'));
    if (state.type) bits.push(pick('f-type'));
    if (state.ctx) bits.push(pick('f-ctx'));
    $('filter-summary').textContent = '· ' + bits.join(' · ');
  }

  // ---------------------------------------------------------------- shooters panel
  let last = { idx: [], league: [] };
  function select(sel) {
    state.sel = isSel(sel.kind, sel.key) ? null : sel;  // a second click closes it
    render();
    if (state.sel && window.matchMedia('(max-width: 900px)').matches) $('zone-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function renderPanel() {
    const P = $('zone-panel');
    P.textContent = '';
    const sel = state.sel;
    if (!sel) {
      const p = document.createElement('p'); p.className = 'muted';
      p.textContent = 'Click a zone, a hexagon, a shot or a row of the zone table to list everyone who shot from there, with their percentages.';
      P.appendChild(p);
      return;
    }
    const ids = last.idx.filter(function (i) {
      if (sel.kind === 'zone') return Z[i] === sel.key;
      const h = hexOf(i); return h[0] + ',' + h[1] === sel.key;
    });
    const by = {};
    let a = 0, m = 0, exp = 0;
    ids.forEach(function (i) {
      const r = by[S.p[i]] || (by[S.p[i]] = { p: S.p[i], t: S.t[i], a: 0, m: 0, exp: 0 });
      r.a++; r.m += S.m[i]; r.exp += last.league[Z[i]];
      a++; m += S.m[i]; exp += last.league[Z[i]];
    });
    const rows = Object.keys(by).map(function (k) { return by[k]; });
    const minA = 3;
    rows.sort(state.panelSort === 'pct'
      ? function (x, y) { return ((y.a >= minA) - (x.a >= minA)) || (y.m / y.a - x.m / x.a) || y.a - x.a; }
      : function (x, y) { return y.a - x.a || y.m - x.m; });
    const head = document.createElement('div'); head.className = 'panel-head';
    const h = document.createElement('h3');
    h.textContent = sel.kind === 'zone' ? ZONES[sel.key][1] : 'This spot';
    const close = document.createElement('button'); close.type = 'button'; close.className = 'link-btn'; close.textContent = 'Close';
    close.setAttribute('aria-label', 'Close the shooters list');
    close.addEventListener('click', function () { state.sel = null; render(); });
    head.appendChild(h); head.appendChild(close);
    P.appendChild(head);
    const sum = document.createElement('p'); sum.className = 'muted';
    sum.textContent = a ? m + '/' + a + ', FG ' + f1(pct(m, a)) + '% (league ' + f1(100 * exp / a) + '%) · ' + rows.length +
      (rows.length === 1 ? ' player' : ' players') + '. Follows the filters above.' : 'No shots from here with these filters.';
    P.appendChild(sum);
    if (!rows.length) return;
    const segd = document.createElement('div'); segd.className = 'seg'; segd.setAttribute('role', 'group'); segd.setAttribute('aria-label', 'Sort shooters');
    [['att', 'Most shots'], ['pct', 'Best FG%']].forEach(function (o) {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = o[1];
      b.setAttribute('aria-pressed', String((state.panelSort || 'att') === o[0]));
      b.addEventListener('click', function () { state.panelSort = o[0]; renderPanel(); });
      segd.appendChild(b);
    });
    P.appendChild(segd);
    const wrap = document.createElement('div'); wrap.className = 'table-wrap';
    const tbl = document.createElement('table');
    const hr = tbl.createTHead().insertRow();
    ['Player', 'FGM–FGA', 'FG%', '±'].forEach(function (x, i) {
      const th = document.createElement('th'); th.textContent = x; if (i) th.className = 'num';
      if (i === 3) th.title = 'FG% minus the league FG% from the same zone';
      hr.appendChild(th);
    });
    const body = tbl.createTBody();
    rows.forEach(function (r) {
      const tr = body.insertRow();
      const fg = pct(r.m, r.a), d = fg - 100 * r.exp / r.a;
      const td0 = tr.insertCell();
      td0.textContent = D.players[r.p];
      if (state.team < 0 || state.side === 'def') {
        const t = document.createElement('small'); t.textContent = ' ' + tname(r.t); td0.appendChild(t);
      }
      [r.m + '–' + r.a, f1(fg), sgn(d)].forEach(function (v, i) {
        const td = tr.insertCell(); td.textContent = v; td.className = 'num';
        if (i === 2 && r.a >= minA) td.className = 'num ' + (d >= 2 ? 'up' : d <= -2 ? 'down' : '');
      });
      if (r.a < minA) tr.className = 'muted';
    });
    wrap.appendChild(tbl);
    P.appendChild(wrap);
    if (state.panelSort === 'pct') {
      const n = document.createElement('p'); n.className = 'muted';
      n.textContent = 'Players with fewer than ' + minA + ' shots from here are listed last.';
      P.appendChild(n);
    }
  }

  // ---------------------------------------------------------------- controls
  function options(sel, list, value) {
    list.forEach(function (o) {
      const op = document.createElement('option'); op.value = o[0]; op.textContent = o[1];
      if (String(o[0]) === String(value)) op.selected = true;
      sel.appendChild(op);
    });
  }
  options($('f-team'), D.teams.map(function (t, i) { return [i, t[1]]; }).sort(function (a, b) { return a[1].localeCompare(b[1]); }));
  options($('f-phase'), (D.phases.length > 1 ? [[-1, 'All phases']] : []).concat(D.phases.map(function (p, i) { return [i, p[1]]; })), state.phase);
  if (state.phase < 0 && D.phases.length === 1) state.phase = 0;
  function fillPlayers() {
    const sel = $('f-player');
    while (sel.options.length > 1) sel.remove(1);
    state.player = -1;
    if (state.team < 0) return;
    const count = {};
    for (let i = 0; i < N; i++) if (S.t[i] === state.team) count[S.p[i]] = (count[S.p[i]] || 0) + 1;
    options(sel, Object.keys(count).sort(function (a, b) { return count[b] - count[a]; })
      .map(function (p) { return [p, D.players[p] + ' (' + count[p] + ')']; }));
  }
  function syncPlayer() { $('player-wrap').hidden = state.team < 0 || state.side === 'def'; }
  $('f-team').addEventListener('change', function (e) { state.team = +e.target.value; fillPlayers(); syncPlayer(); render(); });
  $('f-player').addEventListener('change', function (e) { state.player = +e.target.value; render(); });
  $('f-phase').addEventListener('change', function (e) { state.phase = +e.target.value; render(); });
  $('f-split').addEventListener('change', function (e) { state.split = e.target.value; render(); });
  $('f-type').addEventListener('change', function (e) { state.type = +e.target.value; render(); });
  $('f-ctx').addEventListener('change', function (e) { state.ctx = +e.target.value; render(); });
  $('season-pick').addEventListener('change', function (e) { window.location.href = e.target.value; });
  function seg(attr) {
    document.querySelectorAll('[data-' + attr + ']').forEach(function (b) {
      b.addEventListener('click', function () {
        state[attr] = b.getAttribute('data-' + attr);
        document.querySelectorAll('[data-' + attr + ']').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)); });
        syncPlayer();
        render();
      });
    });
  }
  seg('view'); seg('side');
  if (FIXED) {
    state.team = D.teams.findIndex(function (t) { return t[0] === FIXED; });
    $('f-team').value = String(state.team);
    fillPlayers();
  }
  syncPlayer();
  // the Filters section always starts collapsed; drop the open/closed state older versions remembered
  try { localStorage.removeItem('el-shot-filters'); } catch (e) { /* storage unavailable */ }
  render();
})();

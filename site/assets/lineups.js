// Team page, Lineups tab: five-, three- and two-man lineups and each player's on/off numbers.
// Data comes from <script id="lineup-data">, written by elstats/lineups.py: one row per stint
// [game, p1..p5, seconds, points, points allowed, possessions, opponent possessions].
(function () {
  'use strict';
  const D = JSON.parse(document.getElementById('lineup-data').textContent);
  const NS = 'http://www.w3.org/2000/svg';
  const $ = function (id) { return document.getElementById(id); };
  const PAGE = 25;
  const rs = D.phases.findIndex(function (p) { return p[0] === 'RS'; });
  const state = { phase: rs, split: 'all', mins: 15, size: 5, sort: 'min', desc: true, osort: 'diff', odesc: true, shown: PAGE };
  const f1 = function (v, d) { return isNaN(v) ? '–' : v.toFixed(d === undefined ? 1 : d).replace('-', '−'); };
  const sgn = function (v, d) { return isNaN(v) ? '–' : (v > 0 ? '+' : '') + f1(v, d); };
  function clock(secs) { const m = Math.floor(secs / 60), s = Math.round(secs % 60); return m + ':' + String(s).padStart(2, '0'); }

  // ---------------------------------------------------------------- filtering
  function games() {
    let gs = D.games.map(function (g, i) { return i; }).filter(function (i) {
      const g = D.games[i];
      if (state.phase >= 0 && g[1] !== state.phase) return false;
      if (state.split === 'home' && !g[2]) return false;
      if (state.split === 'away' && g[2]) return false;
      if (state.split === 'won' && g[4] <= g[5]) return false;
      if (state.split === 'lost' && g[4] > g[5]) return false;
      return true;
    });
    if (state.split === 'last5') gs = gs.slice(-5);
    if (state.split === 'last10') gs = gs.slice(-10);
    const set = {};
    gs.forEach(function (i) { set[i] = 1; });
    return set;
  }
  function blank() { return { secs: 0, pts: 0, opp: 0, poss: 0, oposs: 0, g: {} }; }
  function add(A, r) {
    A.secs += r[6]; A.pts += r[7]; A.opp += r[8]; A.poss += r[9]; A.oposs += r[10]; A.g[r[0]] = 1;
  }
  function rate(A) {
    const p = (A.poss + A.oposs) / 2;
    A.p = p; A.ortg = p ? 100 * A.pts / p : NaN; A.drtg = p ? 100 * A.opp / p : NaN; A.net = A.ortg - A.drtg;
    A.gp = Object.keys(A.g).length; A.min = A.secs / 60; A.pm = A.pts - A.opp;
    return A;
  }
  function combos(five, k) {
    if (k === 5) return [five];
    const out = [];
    (function rec(start, acc) {
      if (acc.length === k) { out.push(acc.slice()); return; }
      for (let i = start; i < five.length; i++) { acc.push(five[i]); rec(i + 1, acc); acc.pop(); }
    })(0, []);
    return out;
  }

  // ---------------------------------------------------------------- tables
  function table(t, cols, list, sortKey, desc, onSort, cell) {
    t.textContent = '';
    const hr = t.createTHead().insertRow();
    cols.forEach(function (c) {
      const th = document.createElement('th');
      th.textContent = c[1]; th.scope = 'col';
      if (c[2] !== 'text') th.className = 'num';
      if (c[3]) th.title = c[3];
      if (c[2] !== 'text') {
        th.tabIndex = 0;
        if (c[0] === sortKey) th.setAttribute('aria-sort', desc ? 'descending' : 'ascending');
        const go = function () { onSort(c[0]); };
        th.addEventListener('click', go);
        th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
      }
      hr.appendChild(th);
    });
    const body = t.createTBody();
    list.forEach(function (A) {
      const tr = body.insertRow();
      cols.forEach(function (c) {
        const td = tr.insertCell();
        const v = cell(A, c[0]);
        td.textContent = v[0];
        if (c[2] !== 'text') td.className = 'num' + (v[1] ? ' ' + v[1] : '');
      });
    });
  }
  const tone = function (v) { return isNaN(v) || Math.abs(v) < 0.05 ? '' : v > 0 ? 'up' : 'down'; };
  const LCOLS = [['who', 'Lineup', 'text'], ['gp', 'GP', 'int', 'Games the lineup played in'], ['min', 'MIN', 'num', 'Minutes together'],
    ['p', 'POSS', 'num', 'Possessions'], ['pm', '+/−', 'num', 'Points scored minus allowed'], ['ortg', 'ORTG', 'num', 'Points scored per 100 possessions'],
    ['drtg', 'DRTG', 'num', 'Points allowed per 100 possessions'], ['net', 'NET', 'num', 'ORTG − DRTG']];
  function lineupCell(A, k) {
    switch (k) {
      case 'who': return [A.key.map(function (i) { return D.short[i]; }).join(' · ')];
      case 'gp': return [String(A.gp)];
      case 'min': return [clock(A.secs)];
      case 'p': return [f1(A.p, 0)];
      case 'pm': return [sgn(A.pm, 0), tone(A.pm)];
      case 'net': return [sgn(A.net), tone(A.net)];
      default: return [f1(A[k])];
    }
  }
  const OCOLS = [['who', 'Player', 'text'], ['min', 'MIN ON', 'num', 'Minutes on the court'], ['share', 'SHARE', 'num', 'Share of the team’s minutes'],
    ['on_ortg', 'ON ORTG', 'num'], ['on_drtg', 'ON DRTG', 'num'], ['on_net', 'ON NET', 'num'],
    ['off_net', 'OFF NET', 'num', 'Team net rating while he sits'], ['diff', 'ON − OFF', 'num', 'Net rating on minus off'],
    ['off_ortg', 'OFF ORTG', 'num'], ['off_drtg', 'OFF DRTG', 'num']];
  function onoffCell(O, k) {
    switch (k) {
      case 'who': return [D.players[O.p]];
      case 'min': return [clock(O.on.secs)];
      case 'share': return [f1(O.share, 0) + '%'];
      case 'on_net': return [sgn(O.on.net), tone(O.on.net)];
      case 'off_net': return [sgn(O.off.net), tone(O.off.net)];
      case 'diff': return [sgn(O.diff), tone(O.diff)];
      case 'on_ortg': return [f1(O.on.ortg)];
      case 'on_drtg': return [f1(O.on.drtg)];
      case 'off_ortg': return [f1(O.off.ortg)];
      case 'off_drtg': return [f1(O.off.drtg)];
    }
    return [''];
  }
  function okey(O, k) {
    if (k === 'min') return O.on.secs;
    if (k === 'share' || k === 'diff') return O[k];
    const parts = k.split('_');
    return O[parts[0]][parts[1]];
  }

  // ---------------------------------------------------------------- render
  function render() {
    const gs = games();
    const rows = D.rows.filter(function (r) { return gs[r[0]]; });
    const total = blank();
    rows.forEach(function (r) { add(total, r); });
    rate(total);
    // lineups
    const by = {};
    rows.forEach(function (r) {
      combos(r.slice(1, 6).sort(function (a, b) { return D.short[a].localeCompare(D.short[b]); }), state.size).forEach(function (c) {
        const k = c.join(',');
        if (!by[k]) { by[k] = blank(); by[k].key = c; }
        add(by[k], r);
      });
    });
    const all = Object.keys(by).map(function (k) { return rate(by[k]); });
    const list = all.filter(function (A) { return A.min >= state.mins; });
    const sv = function (A) { const v = state.sort === 'min' ? A.secs : A[state.sort]; return isNaN(v) ? -Infinity : v; };
    list.sort(function (a, b) { return state.desc ? sv(b) - sv(a) : sv(a) - sv(b); });
    table($('lineup-table'), LCOLS, list.slice(0, state.shown), state.sort, state.desc, function (k) {
      if (state.sort === k) state.desc = !state.desc; else { state.sort = k; state.desc = k !== 'drtg'; }
      render();
    }, lineupCell);
    $('more').hidden = list.length <= state.shown;
    $('more').textContent = 'Show more (' + (list.length - state.shown) + ' more)';
    const n = Object.keys(gs).length;
    const size = { 5: 'five-man lineups', 3: 'three-man groups', 2: 'two-man pairs' }[state.size];
    $('lineup-note').textContent = list.length + ' of ' + all.length + ' ' + size + ' played at least ' + state.mins +
      ' minutes together in ' + n + (n === 1 ? ' game' : ' games') + '. The team: ' + sgn(total.net) + ' net rating over ' +
      f1(total.p, 0) + ' possessions. Click a column to sort.';
    // on / off
    const on = {};
    rows.forEach(function (r) {
      r.slice(1, 6).forEach(function (p) { if (!on[p]) on[p] = blank(); add(on[p], r); });
    });
    const people = Object.keys(on).map(function (p) {
      const A = rate(on[p]);
      const off = rate({ secs: total.secs - A.secs, pts: total.pts - A.pts, opp: total.opp - A.opp, poss: total.poss - A.poss,
        oposs: total.oposs - A.oposs, g: {} });
      return { p: +p, on: A, off: off, diff: A.net - off.net, share: total.secs ? 100 * A.secs / total.secs : 0 };
    });
    const ov = function (O) { const v = okey(O, state.osort); return isNaN(v) ? -Infinity : v; };
    people.sort(function (a, b) { return state.odesc ? ov(b) - ov(a) : ov(a) - ov(b); });
    table($('onoff-table'), OCOLS, people, state.osort, state.odesc, function (k) {
      if (state.osort === k) state.odesc = !state.odesc; else { state.osort = k; state.odesc = !/drtg$/.test(k); }
      render();
    }, onoffCell);
    chart(people.filter(function (O) { return O.share >= 10 && O.off.secs >= 600; }));
    summarise(n);
  }

  function el(tag, attrs, txt) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (txt !== undefined) e.textContent = txt;
    return e;
  }
  function chart(list) {
    const box = $('onoff-chart');
    box.textContent = '';
    list = list.slice().sort(function (a, b) { return b.diff - a.diff; });
    $('onoff-caption').textContent = 'Net rating with the player on the court minus with him off it. Players with at least 10% of the ' +
      'team’s minutes and 10 minutes off. Bars start at zero; hover for the numbers.';
    if (!list.length) { box.textContent = 'Not enough minutes yet.'; return; }
    const rowH = 24, ml = 170, mr = 56, mt = 6, mb = 24, w = 720, h = mt + mb + rowH * list.length;
    const ext = Math.max(5, Math.max.apply(null, list.map(function (O) { return Math.abs(O.diff); })));
    const sx = function (v) { return ml + (v + ext) / (2 * ext) * (w - ml - mr); };
    const s = el('svg', { class: 'chart', viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': 'On minus off net rating' });
    const step = ext > 40 ? 20 : ext > 20 ? 10 : 5;
    for (let t = -Math.floor(ext / step) * step; t <= ext; t += step) {
      s.appendChild(el('line', { class: t === 0 ? 'zero' : 'grid', x1: sx(t), x2: sx(t), y1: mt, y2: h - mb }));
      s.appendChild(el('text', { x: sx(t), y: h - mb + 16, 'text-anchor': 'middle' }, (t > 0 ? '+' : '') + t));
    }
    list.forEach(function (O, i) {
      const y = mt + rowH * (i + 0.5);
      const g = el('g', { class: 'mark row', tabindex: '0', 'data-tip': D.players[O.p] + ': on ' + sgn(O.on.net) + ', off ' + sgn(O.off.net) +
        ' (' + sgn(O.diff) + ') · ' + clock(O.on.secs) + ' on court' });
      g.appendChild(el('rect', { class: 'hit', x: 0, y: y - rowH / 2, width: w, height: rowH }));
      g.appendChild(el('text', { class: 'name', x: ml - 10, y: y, 'text-anchor': 'end', dy: '0.32em' }, D.players[O.p]));
      g.appendChild(el('line', { class: 'bar ' + (O.diff >= 0 ? 'up' : 'down'), x1: sx(0), x2: sx(O.diff), y1: y, y2: y, 'stroke-width': 10 }));
      g.appendChild(el('text', { class: 'value', x: w - mr + 8, y: y, dy: '0.32em' }, sgn(O.diff)));
      s.appendChild(g);
    });
    const wrap = document.createElement('div'); wrap.className = 'chart-wrap'; wrap.appendChild(s); box.appendChild(wrap);
  }

  function summarise(n) {
    const bits = [D.label];
    if (state.phase >= 0 && D.phases.length > 1) bits.push(D.phases[state.phase][1]);
    const split = $('f-split');
    if (state.split !== 'all') bits.push(split.options[split.selectedIndex].text);
    bits.push(n + ' games', state.mins + '+ min together');
    $('filter-summary').textContent = '· ' + bits.join(' · ');
  }

  // ---------------------------------------------------------------- controls
  const ph = $('f-phase');
  (D.phases.length > 1 ? [[-1, 'All phases']] : []).concat(D.phases.map(function (p, i) { return [i, p[1]]; })).forEach(function (o) {
    const op = document.createElement('option'); op.value = o[0]; op.textContent = o[1];
    if (o[0] === state.phase) op.selected = true;
    ph.appendChild(op);
  });
  if (state.phase < 0 && D.phases.length === 1) state.phase = 0;
  const reset = function () { state.shown = PAGE; render(); };
  ph.addEventListener('change', function (e) { state.phase = +e.target.value; reset(); });
  $('f-split').addEventListener('change', function (e) { state.split = e.target.value; reset(); });
  $('f-mins').addEventListener('input', function (e) { state.mins = Math.max(0, +e.target.value || 0); reset(); });
  $('season-pick').addEventListener('change', function (e) { window.location.href = e.target.value; });
  $('more').addEventListener('click', function () { state.shown += PAGE; render(); });
  document.querySelectorAll('[data-size]').forEach(function (b) {
    b.addEventListener('click', function () {
      state.size = +b.getAttribute('data-size');
      document.querySelectorAll('[data-size]').forEach(function (o) { o.setAttribute('aria-pressed', String(o === b)); });
      // smaller groups share more minutes, so raise the default floor with them
      const m = { 5: 15, 3: 40, 2: 60 }[state.size];
      $('f-mins').value = String(m); state.mins = m;
      reset();
    });
  });
  render();
})();

// Tooltips for chart marks (hover, keyboard focus, tap), click-to-sort tables and the light / dark switch.
(function () {
  const root = document.documentElement;
  const dark = window.matchMedia('(prefers-color-scheme: dark)');
  function isDark() {
    const t = root.getAttribute('data-theme');
    return t ? t === 'dark' : dark.matches;
  }
  const switches = document.querySelectorAll('.theme-switch');
  function sync() { switches.forEach(function (b) { b.setAttribute('aria-checked', isDark() ? 'true' : 'false'); }); }
  switches.forEach(function (b) {
    b.addEventListener('click', function () {
      const next = isDark() ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('elstats-theme', next); } catch (e) {}
      sync();
    });
  });
  if (dark.addEventListener) dark.addEventListener('change', sync);
  sync();

  const tip = document.getElementById('tip');
  function show(el, x, y) {
    tip.textContent = el.getAttribute('data-tip');
    tip.hidden = false;
    const r = tip.getBoundingClientRect();
    let left = x + 14, top = y + 14;
    if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
    if (left < 8) left = 8;
    if (top + r.height > window.innerHeight - 8) top = y - r.height - 14;
    tip.style.left = left + 'px'; tip.style.top = top + 'px';
  }
  function hide() { if (tip) tip.hidden = true; }
  if (tip) {
    // delegated, so marks drawn later by page scripts get tooltips too
    const target = function (e) { return e.target.closest ? e.target.closest('[data-tip]') : null; };
    document.addEventListener('pointermove', function (e) {
      const el = target(e);
      if (el) show(el, e.clientX, e.clientY); else hide();
    });
    document.addEventListener('focusin', function (e) {
      const el = target(e);
      if (!el) return;
      const b = el.getBoundingClientRect(); show(el, b.left + b.width / 2, b.top + b.height / 2);
    });
    document.addEventListener('focusout', hide);
    window.addEventListener('scroll', hide, { passive: true });
  }

  function value(td) {
    const t = td.textContent.trim().replace('\u2212', '-').replace('%', '');
    if (t === '' || t === '\u2013') return null;
    const m = t.match(/^[-+]?\d+(\.\d+)?/);
    return m && /^[-+]?[\d.]+(\u2013\d+)?$/.test(t.split(' ')[0]) ? parseFloat(m[0]) : t.toLowerCase();
  }
  document.querySelectorAll('table.sortable').forEach(function (table) {
    const ths = table.querySelectorAll('th');
    ths.forEach(function (th, i) {
      th.tabIndex = 0;
      function sort() {
        const desc = th.getAttribute('aria-sort') !== 'descending';
        ths.forEach(function (h) { h.removeAttribute('aria-sort'); });
        th.setAttribute('aria-sort', desc ? 'descending' : 'ascending');
        const body = table.tBodies[0];
        const rows = Array.from(body.rows);
        rows.sort(function (a, b) {
          const x = value(a.cells[i]), y = value(b.cells[i]);
          if (x === null) return 1; if (y === null) return -1;
          const c = (typeof x === 'number' && typeof y === 'number') ? x - y : String(x).localeCompare(String(y));
          return desc ? -c : c;
        });
        rows.forEach(function (r) { body.appendChild(r); });
      }
      th.addEventListener('click', sort);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sort(); } });
    });
  });
})();

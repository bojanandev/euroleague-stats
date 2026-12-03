"""Small inline-SVG charts for the round pages.

Every mark that carries a value has a ``data-tip`` attribute; ``site.js`` turns those into hover
and focus tooltips. Colours come from CSS classes (see ``site.css``) so the charts follow the
page's light / dark theme.
"""
from __future__ import annotations

from html import escape

import numpy as np


def _scale(d0, d1, r0, r1):
    span = (d1 - d0) or 1.0
    return lambda v: r0 + (v - d0) / span * (r1 - r0)


def _ticks(lo, hi, n=5):
    """Round tick values covering [lo, hi]."""
    raw = (hi - lo) / max(n, 1)
    mag = 10 ** np.floor(np.log10(raw)) if raw > 0 else 1
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
    start = np.ceil(lo / step) * step
    return [round(v, 6) for v in np.arange(start, hi + step * 0.001, step)]


def _fmt(v):
    return f"{v:g}"


def _tip(text: str) -> str:
    return f'data-tip="{escape(text, quote=True)}" tabindex="0"'


def _frame(w, h, label, body):
    return (f'<div class="chart-wrap"><svg class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label)}" '
            f'preserveAspectRatio="xMidYMid meet">{body}</svg></div>')


def scatter(points: list[dict], *, x_label: str, y_label: str, ref_y: float | None = None,
            ref_label: str = "", title: str = "") -> str:
    """points: dicts with x, y, tip, and optional label / highlight."""
    w, h, ml, mr, mt, mb = 720, 440, 52, 16, 16, 46
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys + ([ref_y] if ref_y is not None else [])), max(ys)
    padx, pady = (x1 - x0) * 0.05 or 1, (y1 - y0) * 0.06 or 1
    x0, x1, y0, y1 = x0 - padx, x1 + padx, y0 - pady, y1 + pady
    sx, sy = _scale(x0, x1, ml, w - mr), _scale(y0, y1, h - mb, mt)
    out = []
    for t in _ticks(y0, y1):
        out.append(f'<line class="grid" x1="{ml}" x2="{w - mr}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>'
                   f'<text class="tick" x="{ml - 6}" y="{sy(t):.1f}" text-anchor="end" dy="0.32em">{_fmt(t)}</text>')
    for t in _ticks(x0, x1, 8):
        out.append(f'<line class="grid" x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{mt}" y2="{h - mb}"/>'
                   f'<text class="tick" x="{sx(t):.1f}" y="{h - mb + 16}" text-anchor="middle">{_fmt(t)}</text>')
    out.append(f'<text class="axis-label" x="{(ml + w - mr) / 2}" y="{h - 6}" text-anchor="middle">{escape(x_label)}</text>')
    out.append(f'<text class="axis-label" transform="translate(13,{(mt + h - mb) / 2}) rotate(-90)" '
               f'text-anchor="middle">{escape(y_label)}</text>')
    if ref_y is not None:
        out.append(f'<line class="ref" x1="{ml}" x2="{w - mr}" y1="{sy(ref_y):.1f}" y2="{sy(ref_y):.1f}"/>'
                   f'<text class="tick ref-label" x="{w - mr - 2}" y="{sy(ref_y) + 14:.1f}" text-anchor="end">{escape(ref_label)}</text>')
    for p in sorted(points, key=lambda p: p.get("highlight", False)):
        cls = "dot hi" if p.get("highlight") else "dot"
        r = 6 if p.get("highlight") else 4
        out.append(f'<g class="mark" {_tip(p["tip"])}><circle class="hit" cx="{sx(p["x"]):.1f}" '
                   f'cy="{sy(p["y"]):.1f}" r="11"/><circle class="{cls}" cx="{sx(p["x"]):.1f}" '
                   f'cy="{sy(p["y"]):.1f}" r="{r}"/></g>')
    placed: list[tuple[float, float, float]] = []  # x, y, width of labels already drawn
    for p in sorted((p for p in points if p.get("label")), key=lambda p: sy(p["y"])):
        x, y, lw = sx(p["x"]) + 8, sy(p["y"]) - 7, 6.2 * len(p["label"])
        if x + lw > w - mr:  # flip to the left of the dot near the right edge
            x = sx(p["x"]) - 8 - lw
        for _ in range(6):  # nudge down past labels it would overlap
            hit = [q for q in placed if abs(q[1] - y) < 13 and x < q[0] + q[2] and q[0] < x + lw]
            if not hit:
                break
            y = max(q[1] for q in hit) + 13
        placed.append((x, y, lw))
        out.append(f'<text class="label" x="{x:.1f}" y="{y:.1f}">{escape(p["label"])}</text>')
    return _frame(w, h, title or y_label, "".join(out))


def dumbbell(rows: list[dict], *, x_label: str, title: str = "") -> str:
    """rows (top to bottom): name, a (start value), b (end value), tip."""
    row_h, ml, mr, mt, mb, w = 26, 128, 16, 8, 40, 720
    h = mt + mb + row_h * len(rows)
    vals = [r["a"] for r in rows] + [r["b"] for r in rows] + [0]
    x0, x1 = min(vals), max(vals)
    pad = (x1 - x0) * 0.04 or 1
    sx = _scale(x0 - pad, x1 + pad, ml, w - mr)
    out = []
    for t in _ticks(x0 - pad, x1 + pad, 8):
        out.append(f'<line class="grid" x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{mt}" y2="{h - mb}"/>'
                   f'<text class="tick" x="{sx(t):.1f}" y="{h - mb + 16}" text-anchor="middle">{_fmt(t)}</text>')
    out.append(f'<line class="zero" x1="{sx(0):.1f}" x2="{sx(0):.1f}" y1="{mt}" y2="{h - mb}"/>')
    out.append(f'<text class="axis-label" x="{(ml + w - mr) / 2}" y="{h - 6}" text-anchor="middle">{escape(x_label)}</text>')
    for i, r in enumerate(rows):
        y = mt + row_h * (i + 0.5)
        cls = "up" if r["b"] >= r["a"] else "down"
        out.append(f'<g class="mark row" {_tip(r["tip"])}>'
                   f'<rect class="hit" x="0" y="{y - row_h / 2:.1f}" width="{w}" height="{row_h}"/>'
                   f'<text class="name" x="{ml - 10}" y="{y:.1f}" text-anchor="end" dy="0.32em">{escape(r["name"])}</text>'
                   f'<line class="bar {cls}" x1="{sx(r["a"]):.1f}" x2="{sx(r["b"]):.1f}" y1="{y:.1f}" y2="{y:.1f}"/>'
                   f'<circle class="dot base" cx="{sx(r["a"]):.1f}" cy="{y:.1f}" r="4.5"/>'
                   f'<circle class="dot {cls}" cx="{sx(r["b"]):.1f}" cy="{y:.1f}" r="6"/></g>')
    return _frame(w, h, title or x_label, "".join(out))


def small_multiples(panels: list[dict], labels: list[str], current: int, title: str = "") -> str:
    """panels: dicts with title, values (one per label), fmt. ``current`` is the highlighted index."""
    pw, ph, gap, mt, mb = 172, 150, 10, 30, 30
    w = len(panels) * pw + (len(panels) - 1) * gap
    out = []
    for k, p in enumerate(panels):
        ox = k * (pw + gap)
        vals = p["values"]
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.35 or abs(hi) * 0.01 or 1
        sy = _scale(lo - pad, hi + pad, ph - mb, mt + 14)
        sx = _scale(0, len(vals) - 1, ox + 22, ox + pw - 22)
        out.append(f'<text class="panel-title" x="{ox}" y="14">{escape(p["title"])}</text>')
        out.append(f'<line class="grid" x1="{ox}" x2="{ox + pw}" y1="{ph - mb}" y2="{ph - mb}"/>')
        pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(vals))
        out.append(f'<polyline class="trend" points="{pts}"/>')
        for i, v in enumerate(vals):
            txt = p["fmt"](v)
            cls = "dot hi" if i == current else "dot"
            out.append(f'<g class="mark" {_tip(f"{labels[i]}: {txt}")}>'
                       f'<circle class="hit" cx="{sx(i):.1f}" cy="{sy(v):.1f}" r="12"/>'
                       f'<circle class="{cls}" cx="{sx(i):.1f}" cy="{sy(v):.1f}" r="{6 if i == current else 4.5}"/></g>'
                       f'<text class="value" x="{sx(i):.1f}" y="{sy(v) - 10:.1f}" text-anchor="middle">{txt}</text>'
                       f'<text class="tick" x="{sx(i):.1f}" y="{ph - mb + 16}" text-anchor="middle">{escape(labels[i][2:])}</text>')
    return _frame(w, ph, title, "".join(out))

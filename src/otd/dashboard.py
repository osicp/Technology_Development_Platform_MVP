"""Leadership dashboard mock-up (FR-REPORTING): inline SVG charts from a clearly labeled synthetic sample dataset,
plus live read-only counts from the database. Standard library plus markupsafe (already a Jinja2 dependency).

Every label is escaped. SVG is generated server-side, so it needs no script, no chart library and no CSP exception.
The sample data is invented for the demo and is shown under a "Mock-up" banner; it is never mixed with live counts.
"""
from __future__ import annotations

import math
import random
from html import escape
from typing import Any, Iterable

from markupsafe import Markup

MAX_LABEL = 28
SAMPLE_OPPORTUNITIES = [("Engineering", 14), ("Science", 11), ("Medicine", 9), ("Business", 6), ("Nursing", 4),
                        ("Education", 3), ("Arts and Letters", 2)]
SAMPLE_ACCOUNT_ACTIVITY = [("Synthetic Utilities Co.", 22), ("Synthetic Labs Inc.", 17),
                           ("Synthetic School District", 12), ("Synthetic Health Systems", 9),
                           ("Synthetic Water Authority", 7), ("Synthetic Robotics LLC", 5)]
SAMPLE_FACULTY_ACTIVITY = [
    {"faculty": "Engineering", "new_concepts": 14, "outreach": 41, "approved": 9, "negotiations": 3},
    {"faculty": "Science", "new_concepts": 11, "outreach": 33, "approved": 7, "negotiations": 2},
    {"faculty": "Medicine", "new_concepts": 9, "outreach": 24, "approved": 5, "negotiations": 2},
    {"faculty": "Business", "new_concepts": 6, "outreach": 15, "approved": 4, "negotiations": 1},
    {"faculty": "Nursing", "new_concepts": 4, "outreach": 9, "approved": 2, "negotiations": 0},
    {"faculty": "Education", "new_concepts": 3, "outreach": 6, "approved": 1, "negotiations": 0},
    {"faculty": "Arts and Letters", "new_concepts": 2, "outreach": 4, "approved": 1, "negotiations": 0},
]
_rng = random.Random(7)  # fixed seed: the same synthetic points on every page load
SAMPLE_SCATTER = [(_rng.randint(0, 40), _rng.randint(0, 8), f"Sample matter {i:02d}") for i in range(1, 21)]


def _num(value: Any) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 0.0
    return n if math.isfinite(n) and n > 0 else 0.0


def _fmt(n: float) -> str:
    return str(int(n)) if n == int(n) else f"{n:g}"


def _short(label: Any) -> str:
    text = str(label)
    return text if len(text) <= MAX_LABEL else text[:MAX_LABEL - 1] + "…"


def _svg(title: str, width: int, height: int, body: str) -> Markup:
    t = escape(str(title), quote=True)
    return Markup(f'<svg class="chart" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
                  f'role="img" aria-label="{t}"><title>{t}</title>{body}</svg>')


def bar_chart_svg(title: str, items: Iterable, width: int = 640) -> Markup:
    items = list(items)
    if not items:
        return _svg(title, width, 60, '<text class="label" x="12" y="34">No data</text>')
    label_w, bar_h, gap, top = 190, 22, 8, 12
    max_bar = width - label_w - 60
    values = [_num(v) for _, v in items]
    biggest = max(values) or 1.0
    parts = []
    for i, ((label, _), value) in enumerate(zip(items, values)):
        y = top + i * (bar_h + gap)
        w = value / biggest * max_bar
        short = escape(_short(label), quote=True)
        parts.append(
            f'<text class="label" x="{label_w - 8}" y="{y + 16}" text-anchor="end">{short}</text>'
            f'<rect class="bar" x="{label_w}" y="{y}" width="{w:.1f}" height="{bar_h}" rx="3">'
            f'<title>{short}: {_fmt(value)}</title></rect>'
            f'<text class="value" x="{label_w + w + 6:.1f}" y="{y + 16}">{_fmt(value)}</text>')
    return _svg(title, width, top * 2 + len(items) * (bar_h + gap) - gap, "".join(parts))


def scatter_svg(title: str, points: Iterable, x_label: str, y_label: str) -> Markup:
    clean = []
    for p in points:
        try:
            x, y, label = p
        except (TypeError, ValueError):
            continue
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and x >= 0 and y >= 0:
            clean.append((float(x), float(y), label))
    width, height, left, bottom, top, right = 640, 360, 64, 52, 16, 20
    if not clean:
        return _svg(title, width, 60, '<text class="label" x="12" y="34">No data</text>')
    plot_w, plot_h = width - left - right, height - top - bottom
    max_x = max(x for x, _, _ in clean) or 1.0
    max_y = max(y for _, y, _ in clean) or 1.0
    parts = [f'<line class="axis" x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}"/>',
             f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}"/>',
             f'<text class="label" x="{left}" y="{top + plot_h + 16}">0</text>',
             f'<text class="label" x="{left + plot_w}" y="{top + plot_h + 16}" text-anchor="end">{_fmt(max_x)}</text>',
             f'<text class="label" x="{left - 8}" y="{top + 10}" text-anchor="end">{_fmt(max_y)}</text>',
             f'<text class="label" x="{left + plot_w / 2}" y="{height - 8}" text-anchor="middle">'
             f'{escape(str(x_label))}</text>',
             f'<text class="label" x="14" y="{top + plot_h / 2}" text-anchor="middle" '
             f'transform="rotate(-90 14 {top + plot_h / 2})">{escape(str(y_label))}</text>']
    for x, y, label in clean:
        cx, cy = left + x / max_x * plot_w, top + plot_h - y / max_y * plot_h
        parts.append(f'<circle class="dot" cx="{cx:.1f}" cy="{cy:.1f}" r="5">'
                     f'<title>{escape(_short(label), quote=True)}: {_fmt(x)} days idle, {_fmt(y)} deliverables'
                     f'</title></circle>')
    return _svg(title, width, height, "".join(parts))


def faculty_totals(rows: Iterable[dict]) -> dict:
    rows = list(rows)
    return {key: sum(r[key] for r in rows) for key in ("new_concepts", "outreach", "approved", "negotiations")}


def sample_dashboard() -> dict:
    return {
        "charts": {
            "opportunities": bar_chart_svg("New commercialization opportunities by faculty", SAMPLE_OPPORTUNITIES),
            "accounts": bar_chart_svg("Activity by account name", SAMPLE_ACCOUNT_ACTIVITY),
            "scatter": scatter_svg("Idle time versus deliverables per matter", SAMPLE_SCATTER, "Days idle",
                                   "Deliverables"),
        },
        "faculty_rows": sorted(SAMPLE_FACULTY_ACTIVITY, key=lambda r: -r["new_concepts"]),
        "faculty_totals": faculty_totals(SAMPLE_FACULTY_ACTIVITY),
    }


def live_counts(conn) -> dict:
    """Real read-only aggregates. Export-restricted matters are left out: only Chris and Dana may know they exist."""
    with conn.cursor() as cur:
        cur.execute("SELECT m.college_code, COALESCE(c.name, m.college_code), COUNT(*) FROM matter m "
                    "LEFT JOIN college_lookup c ON c.college_code = m.college_code "
                    "WHERE m.export_status <> 'restricted' "
                    "GROUP BY m.college_code, c.name ORDER BY COUNT(*) DESC, m.college_code")
        by_college = [{"college_code": r[0], "name": r[1], "matters": int(r[2])} for r in cur.fetchall()]
        cur.execute("SELECT COUNT(*) FROM deliverable d JOIN matter m ON m.matter_uuid = d.matter_uuid "
                    "WHERE m.export_status <> 'restricted'")
        deliverables = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM crm_contact")
        contacts = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM sync_flag WHERE resolved_at IS NULL")
        flags = int(cur.fetchone()[0])
    return {"matters_total": sum(c["matters"] for c in by_college), "deliverables_total": deliverables,
            "contacts_cached": contacts, "open_flags": flags, "by_college": by_college}

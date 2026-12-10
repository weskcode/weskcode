#!/usr/bin/env python3
"""Refresh assets/heatmap-dark.svg and assets/heatmap-light.svg from GitHub GraphQL."""

from __future__ import annotations

import base64
import json
import math
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICONS_DIR = ROOT / "assets" / "icons"
ASSETS_DIR = ROOT / "assets"

USERNAME = "weskcode"
APP_COUNT_LABEL = "10 apps"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""

LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "cells": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
        "accent": "#39d353",
        "blue": "#58a6ff",
        "grid_line": "#21262d",
        "pin_line": "#30363d",
        "pin_text": "#c9d1d9",
    },
    "light": {
        "bg": "#ffffff",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#656d76",
        "cells": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        "accent": "#1a7f37",
        "blue": "#0969da",
        "grid_line": "#eaeef2",
        "pin_line": "#d0d7de",
        "pin_text": "#1f2328",
    },
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# (YYYY-MM-DD, icon_slug, label, lane_y, align, est_text_w, is_app_store)
MILESTONES = [
    ("2026-02-03", "sunhat",          "SunHat",          116, "center", 36, False),
    ("2026-03-26", "quotereaper",     "QuoteReaper",     116, "center", 60, False),
    ("2026-05-05", "rhoids",          "RHOIDS",           91, "center", 38, True),
    ("2026-06-09", "cheatsheet",      "CheatSheet",      116, "center", 55, True),
    ("2026-07-06", "words-of-winter", "Words of Winter",  66, "center", 76, False),
    ("2026-08-27", "neuronook",       "NeuroNook 1.1",   116, "right",  68, True),
    ("2026-09-10", "nudge",           "Nudge",            91, "center", 32, False),
    ("2026-09-22", "unstuck",         "Unstuck",          66, "center", 38, False),
    ("2026-10-20", "tweetstreak",     "TweetStreak",      91, "left",   56, False),
    ("2026-12-06", "aiquest",         "AI Quest",         66, "right",  42, True),
]


def fetch_calendar() -> dict:
    proc = subprocess.run(
        ["gh", "api", "graphql", "-f", f"login={USERNAME}", "-f", f"query={GRAPHQL_QUERY}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def load_icon_data_uris() -> dict[str, str]:
    sips = shutil.which("sips")
    uris: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for _, slug, *_ in MILESTONES:
            if slug in uris:
                continue
            src = ICONS_DIR / f"{slug}.png"
            target = src
            # Downsample 128px icons to 32px (@2x Retina for 15px display) to keep SVG payload small.
            if sips:
                resized = tmp_dir / f"{slug}.png"
                subprocess.run(
                    [sips, "-z", "32", "32", str(src), "--out", str(resized)],
                    capture_output=True,
                    check=True,
                )
                target = resized
            uris[slug] = "data:image/png;base64," + base64.b64encode(target.read_bytes()).decode("ascii")
    return uris


def month_labels(weeks: list[dict]) -> list[tuple[int, str]]:
    labels = []
    last_m = None
    for wi, w in enumerate(weeks):
        if not w["contributionDays"]:
            continue
        dt = datetime.strptime(w["contributionDays"][0]["date"], "%Y-%m-%d")
        if dt.month != last_m:
            if wi < len(weeks) - 1:
                labels.append((wi, MONTHS[dt.month - 1]))
            last_m = dt.month
    return labels


def find_week_index(weeks: list[dict], target_date: str) -> int | None:
    for wi, w in enumerate(weeks):
        for d in w["contributionDays"]:
            if d["date"] == target_date:
                return wi
    return None


def polyline_length(pts: list[tuple[float, float, int]]) -> float:
    return sum(math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]) for i in range(1, len(pts)))


def format_month_year(date_str: str) -> str:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{MONTHS[dt.month - 1]} {dt.year}"


def render_svg(cal: dict, mode: str, icon_uris: dict[str, str]) -> str:
    t = THEMES[mode]
    weeks = cal["weeks"]
    total = cal["totalContributions"]
    days = [d for w in weeks for d in w["contributionDays"]]
    active = sum(1 for d in days if d["contributionCount"] > 0)

    cur_streak = 0
    for d in reversed(days):
        if d["contributionCount"] > 0:
            cur_streak += 1
        elif cur_streak > 0:
            break

    streak_start_idx = max(0, len(days) - cur_streak)
    streak_start_date = days[streak_start_idx]["date"] if cur_streak > 0 else "9999-12-31"
    range_label = f"{format_month_year(days[0]['date'])} – {format_month_year(days[-1]['date'])}"

    W = 760
    pad_x = 26
    grid_x = pad_x
    n_weeks = len(weeks)
    cell = 10.7
    gap = 2.68
    step = cell + gap
    chart_top = 144.0
    chart_h = 54.0
    chart_bot = chart_top + chart_h
    grid_y = chart_bot + 16.0
    H = int(grid_y + 7 * step + 46)

    week_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    max_week = max(week_totals) or 1

    pts = []
    for wi, wt in enumerate(week_totals):
        cx = grid_x + wi * step + cell / 2.0
        cy = chart_bot - math.sqrt(wt / max_week) * (chart_h - 6.0)
        pts.append((cx, cy, wt))

    line_d = "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
    area_d = f"{line_d}L{pts[-1][0]:.1f},{chart_bot:.1f}L{pts[0][0]:.1f},{chart_bot:.1f}Z"
    line_len = polyline_length(pts) + 12.0
    uid = f"hm-{mode}"

    rects = []
    day_idx = 0
    for wi, w in enumerate(weeks):
        reveal_delay = (wi / max(1, n_weeks)) * 2.2
        for di, day in enumerate(w["contributionDays"]):
            lvl = LEVEL_MAP[day["contributionLevel"]]
            x = grid_x + wi * step
            y = grid_y + di * step
            fill = t["cells"][lvl]
            attrs = ""
            if lvl > 0:
                if cur_streak > 0 and day["date"] >= streak_start_date:
                    pos = day_idx - streak_start_idx
                    streak_delay = 3.2 + (pos / max(1, cur_streak)) * 2.4
                    attrs = (
                        f' class="cs" style="animation:ci 0.45s ease-out {reveal_delay:.2f}s forwards,'
                        f'sg 7.5s ease-in-out {streak_delay:.2f}s infinite"'
                    )
                else:
                    attrs = f' class="cr" style="animation-delay:{reveal_delay:.2f}s"'
            rects.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="2.2" fill="{fill}"{attrs}>'
                f'<title>{day["date"]}: {day["contributionCount"]}</title></rect>'
            )
            day_idx += 1

    m_svg = [
        f'<text x="{grid_x + wi * step:.1f}" y="{grid_y + 7 * step + 14:.1f}" class="lbl">{mname}</text>'
        for wi, mname in month_labels(weeks)
    ]

    pins_svg = []
    icon_sz = 15
    gap_it = 4

    # Pin the NeuroNook v1.0 live marker to the earliest active commit of 2026.
    earliest_2026_wi = next(
        (
            wi
            for wi, w in enumerate(weeks)
            if any(d["date"] >= "2026-01-01" and d["contributionCount"] > 0 for d in w["contributionDays"])
        ),
        None,
    )
    if earliest_2026_wi is not None:
        epx, epy, _ = pts[earliest_2026_wi]
        ely = 66.0
        egx = float(pad_x)
        epop = 0.25 + (earliest_2026_wi / max(1, n_weeks)) * 2.2
        pins_svg.append(
            f'<g class="pp" style="animation-delay:{epop:.2f}s">'
            f'<line x1="{epx:.1f}" y1="{ely + icon_sz + 3:.1f}" x2="{epx:.1f}" y2="{epy - 3:.1f}" stroke="{t["blue"]}" stroke-width="1" stroke-dasharray="2,2" opacity="0.82"/>'
            f'<circle cx="{epx:.1f}" cy="{epy:.1f}" r="2.6" fill="{t["blue"]}"/>'
            f'<image href="{icon_uris["neuronook"]}" x="{egx:.1f}" y="{ely:.1f}" width="{icon_sz}" height="{icon_sz}"/>'
            f'<text x="{egx + icon_sz + gap_it:.1f}" y="{ely + 11.2:.1f}" class="pin" fill="{t["blue"]}">← NeuroNook v1.0 live (May 2025)</text>'
            f'<title>NeuroNook v1.0 live on App Store (May 2025)</title>'
            f'</g>'
        )
    for date_s, slug, label, ly, align, text_w, is_store in MILESTONES:
        wi = find_week_index(weeks, date_s)
        if wi is None:
            continue
        px, py, _ = pts[wi]
        group_w = icon_sz + gap_it + text_w
        if align == "center":
            gx = px - group_w / 2.0
        elif align == "right":
            gx = px - group_w + 6.0
        else:
            gx = px - 6.0
        gx = max(float(pad_x), min(gx, float(W - pad_x) - group_w))
        tx = gx + icon_sz + gap_it
        ty = ly + 11.2
        col = t["blue"] if is_store else t["pin_text"]
        lcol = t["blue"] if is_store else t["pin_line"]
        dcol = t["blue"] if is_store else t["accent"]
        pop_delay = 0.25 + (wi / max(1, n_weeks)) * 2.2
        pins_svg.append(
            f'<g class="pp" style="animation-delay:{pop_delay:.2f}s">'
            f'<line x1="{px:.1f}" y1="{ly + icon_sz + 3:.1f}" x2="{px:.1f}" y2="{py - 3:.1f}" stroke="{lcol}" stroke-width="1" stroke-dasharray="2,2" opacity="0.82"/>'
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.6" fill="{dcol}"/>'
            f'<image href="{icon_uris[slug]}" x="{gx:.1f}" y="{ly:.1f}" width="{icon_sz}" height="{icon_sz}"/>'
            f'<text x="{tx:.1f}" y="{ty:.1f}" class="pin" fill="{col}">{label}</text>'
            f'<title>{label} ({date_s[:7]})</title>'
            f'</g>'
        )

    leg_y = grid_y + 7 * step + 32
    legend = (
        f'<text x="{pad_x}" y="{leg_y}" class="lbl">Private &amp; public repos · {range_label}</text>'
        f'<circle cx="{W - pad_x - 178}" cy="{leg_y - 3.5}" r="3" fill="{t["blue"]}"/>'
        f'<text x="{W - pad_x - 171}" y="{leg_y}" class="lbl">App Store</text>'
        f'<circle cx="{W - pad_x - 104}" cy="{leg_y - 3.5}" r="3" fill="{t["accent"]}"/>'
        f'<text x="{W - pad_x - 97}" y="{leg_y}" class="lbl">Project milestone</text>'
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Wes Keetch 12-month shipping timeline: {total:,} contributions and {cur_streak}-day streak">
<defs><linearGradient id="ag-{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="{t["accent"]}" stop-opacity="0.32"/><stop offset="100%" stop-color="{t["accent"]}" stop-opacity="0.02"/></linearGradient></defs>
<style>
text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}}
.kv{{font-size:16px;font-weight:700;fill:{t["text"]}}}
.ka{{fill:{t["accent"]}}}
.kl{{font-size:10px;font-weight:500;fill:{t["muted"]};text-transform:uppercase;letter-spacing:.4px}}
.lbl{{font-size:9.5px;fill:{t["muted"]}}}
.pin{{font-size:9.5px;font-weight:500}}
.note{{font-size:9.5px;fill:{t["muted"]};font-style:italic}}
.vl{{stroke-dasharray:{line_len:.1f};stroke-dashoffset:{line_len:.1f};animation:dl 2.6s cubic-bezier(.22,1,.36,1) forwards}}
.va{{opacity:0;animation:fi 1.2s ease-out 1.4s forwards}}
.cr,.cs{{opacity:.2}}
.cr{{animation:ci .45s ease-out forwards}}
.pp{{opacity:0;animation:pi .45s ease-out forwards}}
.ed{{animation:bc 2.6s ease-in-out 2.6s infinite}}
@keyframes dl{{to{{stroke-dashoffset:0}}}}
@keyframes fi{{to{{opacity:1}}}}
@keyframes ci{{to{{opacity:1}}}}
@keyframes pi{{from{{opacity:0;transform:translateY(4px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes sg{{0%,100%{{opacity:1}}10%{{opacity:.38}}22%{{opacity:1}}}}
@keyframes bc{{0%,100%{{r:3.5;opacity:.9}}50%{{r:6.5;opacity:.2}}}}
@media (prefers-reduced-motion:reduce){{.vl{{stroke-dashoffset:0;animation:none}}.va,.cr,.cs,.pp{{opacity:1;animation:none!important}}.ed{{animation:none}}}}
</style>
<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="{t["bg"]}" stroke="{t["border"]}"/>
<text x="{pad_x}" y="30" class="kv">{total:,}</text>
<text x="{pad_x}" y="44" class="kl">Contributions (12 mo)</text>
<text x="{pad_x + 178}" y="30" class="kv ka">{cur_streak} days</text>
<text x="{pad_x + 178}" y="44" class="kl">Active Streak</text>
<text x="{pad_x + 318}" y="30" class="kv">{active}</text>
<text x="{pad_x + 318}" y="44" class="kl">Active Days</text>
<text x="{pad_x + 432}" y="30" class="kv">{APP_COUNT_LABEL}</text>
<text x="{pad_x + 432}" y="44" class="kl">iOS &amp; macOS</text>
<text x="{W - pad_x}" y="38" text-anchor="end" class="lbl">12-month shipping timeline</text>
<line x1="{pad_x}" y1="56" x2="{W - pad_x}" y2="56" stroke="{t["grid_line"]}" stroke-width="1"/>
<line x1="{grid_x}" y1="{chart_bot:.1f}" x2="{grid_x + n_weeks * step - gap:.1f}" y2="{chart_bot:.1f}" stroke="{t["grid_line"]}" stroke-width="1"/>
<path d="{area_d}" fill="url(#ag-{uid})" class="va"/>
<path d="{line_d}" fill="none" stroke="{t["accent"]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" class="vl"/>
{"".join(pins_svg)}
<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.5" fill="{t["accent"]}" class="ed"/>
<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3" fill="{t["accent"]}"/>
{"".join(rects)}
{"".join(m_svg)}
{legend}
</svg>
'''


def main() -> None:
    cal = fetch_calendar()
    icon_uris = load_icon_data_uris()
    for mode in ("dark", "light"):
        svg = render_svg(cal, mode, icon_uris)
        ET.fromstring(svg)
        out = ASSETS_DIR / f"heatmap-{mode}.svg"
        out.write_text(svg, encoding="utf-8")
        print(f"Wrote {out.relative_to(ROOT)} ({len(svg.encode('utf-8')):,} bytes)")


if __name__ == "__main__":
    main()

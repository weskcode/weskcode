#!/usr/bin/env python3
"""Refresh assets/heatmap-dark.svg and assets/heatmap-light.svg from GitHub GraphQL."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from html import escape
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
        "page_bg": "#010409",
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
        "store_pill_bg": "rgba(88, 166, 255, 0.08)",
        "store_pill_stroke": "rgba(88, 166, 255, 0.26)",
        "store_pill_hover_bg": "rgba(88, 166, 255, 0.20)",
        "store_pill_hover_stroke": "rgba(88, 166, 255, 0.78)",
        "repo_pill_bg": "rgba(201, 209, 217, 0.06)",
        "repo_pill_stroke": "rgba(201, 209, 217, 0.22)",
        "repo_pill_hover_bg": "rgba(57, 211, 83, 0.14)",
        "repo_pill_hover_stroke": "rgba(57, 211, 83, 0.65)",
        "focus": "#79c0ff",
    },
    "light": {
        "page_bg": "#f6f8fa",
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
        "store_pill_bg": "rgba(9, 105, 218, 0.06)",
        "store_pill_stroke": "rgba(9, 105, 218, 0.24)",
        "store_pill_hover_bg": "rgba(9, 105, 218, 0.14)",
        "store_pill_hover_stroke": "rgba(9, 105, 218, 0.68)",
        "repo_pill_bg": "rgba(31, 35, 40, 0.04)",
        "repo_pill_stroke": "rgba(31, 35, 40, 0.20)",
        "repo_pill_hover_bg": "rgba(26, 127, 55, 0.10)",
        "repo_pill_hover_stroke": "rgba(26, 127, 55, 0.60)",
        "focus": "#0969da",
    },
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass(frozen=True)
class Milestone:
    date: str
    slug: str
    label: str
    lane_y: int
    align: str
    est_text_w: int
    is_app_store: bool
    url: str | None = None
    link_kind: str = ""
    card_name: str = ""


NEURONOOK_STORE_URL = "https://apps.apple.com/us/app/neuronook-daily-mood-check-in/id6745560129"
NEURONOOK_EARLY_TEXT_W = 166

MILESTONES = [
    Milestone("2026-02-03", "sunhat",          "SunHat",          116, "center", 36, False, "https://github.com/weskcode/sunhat",                                         "GitHub",    "SunHat"),
    Milestone("2026-03-26", "quotereaper",     "QuoteReaper",     116, "center", 60, True,  "https://apps.apple.com/us/app/quote-reaper/id6761140857",                    "App Store", "QuoteReaper"),
    Milestone("2026-05-05", "rhoids",          "RHOIDS",           91, "center", 38, True,  "https://apps.apple.com/us/app/toilet-health-timer-rhoids/id6772689484",      "App Store", "RHOIDS"),
    Milestone("2026-06-09", "cheatsheet",      "CheatSheet",      116, "center", 55, True,  "https://apps.apple.com/us/app/liquid-glass-notes-cheatsheet/id6784109231",   "App Store", "CheatSheet"),
    Milestone("2026-07-06", "words-of-winter", "Words of Winter",  66, "center", 76, True,  "https://apps.apple.com/us/app/words-of-winter-quote-quiz/id6760928987",      "App Store", "Words of Winter"),
    Milestone("2026-08-27", "neuronook",       "NeuroNook 1.1",   116, "right",  68, True,  NEURONOOK_STORE_URL,                                                          "App Store", "NeuroNook"),
    Milestone("2026-09-10", "nudge",           "Nudge",            91, "center", 32, False, "https://github.com/weskcode/nudge/releases/latest",                          "GitHub",    "Nudge"),
    Milestone("2026-09-22", "unstuck",         "Unstuck",          66, "center", 38, False),
    Milestone("2026-10-20", "tweetstreak",     "TweetStreak",      91, "left",   56, False),
    Milestone("2026-12-06", "aiquest",         "AI Quest",         66, "right",  42, True,  "https://apps.apple.com/us/app/ai-quest-learn-ai-vocabulary/id6817204527",    "App Store", "AI Quest"),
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
        for m in MILESTONES:
            slug = m.slug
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


def render_svg(cal: dict, mode: str, icon_uris: dict[str, str], *, interactive: bool = False) -> str:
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
            if lvl > 0 and not interactive:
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

    def build_pin(
        *,
        px: float,
        py: float,
        gx: float,
        ly: float,
        text_w: int,
        slug: str,
        label: str,
        title_text: str,
        col: str,
        lcol: str,
        dcol: str,
        pop_delay: float,
        url: str | None,
        is_store: bool,
        link_kind: str,
    ) -> str:
        tx = gx + icon_sz + gap_it
        ty = ly + 11.2
        safe_label = escape(label)
        safe_title = escape(title_text)
        pill_svg = ""
        if interactive and url:
            pill_x = max(float(pad_x) - 4.0, gx - 4.0)
            pill_y = ly - 3.0
            pill_right = min(float(W - pad_x) + 4.0, tx + text_w + 6.0)
            pill_w = max(24.0, pill_right - pill_x)
            pill_h = icon_sz + 6.0
            pill_svg = (
                f'<rect class="pin-pill" x="{pill_x:.1f}" y="{pill_y:.1f}" '
                f'width="{pill_w:.1f}" height="{pill_h:.1f}" rx="5"/>'
            )

        body = (
            f'<line x1="{px:.1f}" y1="{ly + icon_sz + 3:.1f}" x2="{px:.1f}" y2="{py - 3:.1f}" '
            f'stroke="{lcol}" stroke-width="1" stroke-dasharray="2,2" opacity="0.82"/>'
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.6" fill="{dcol}"/>'
            f'{pill_svg}'
            f'<image href="{icon_uris[slug]}" x="{gx:.1f}" y="{ly:.1f}" width="{icon_sz}" height="{icon_sz}"/>'
            f'<text x="{tx:.1f}" y="{ty:.1f}" class="pin" fill="{col}">{safe_label}</text>'
            f'<title>{safe_title}</title>'
        )

        if interactive and url:
            kind_cls = "pin-link--store" if is_store else "pin-link--repo"
            aria = escape(f"{label} — Open on {link_kind}" if link_kind else label, quote=True)
            href = escape(url, quote=True)
            body = (
                f'<a class="pin-link {kind_cls}" href="{href}" target="_blank" '
                f'rel="noopener noreferrer" aria-label="{aria}">{body}</a>'
            )

        g_attrs = "" if interactive else f' class="pp" style="animation-delay:{pop_delay:.2f}s"'
        return f"<g{g_attrs}>{body}</g>"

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
        epop = 0.25 + (earliest_2026_wi / max(1, n_weeks)) * 2.2
        pins_svg.append(
            build_pin(
                px=epx,
                py=epy,
                gx=float(pad_x),
                ly=66.0,
                text_w=NEURONOOK_EARLY_TEXT_W,
                slug="neuronook",
                label="← NeuroNook v1.0 live (May 2025)",
                title_text="NeuroNook v1.0 live on App Store (May 2025)",
                col=t["blue"],
                lcol=t["blue"],
                dcol=t["blue"],
                pop_delay=epop,
                url=NEURONOOK_STORE_URL,
                is_store=True,
                link_kind="App Store",
            )
        )

    # Draw unlinked pins before linked pins so dashed lines stay behind interactive pills.
    ordered_milestones = sorted(MILESTONES, key=lambda m: bool(m.url)) if interactive else MILESTONES
    for m in ordered_milestones:
        wi = find_week_index(weeks, m.date)
        if wi is None:
            continue
        px, py, _ = pts[wi]
        group_w = icon_sz + gap_it + m.est_text_w
        if m.align == "center":
            gx = px - group_w / 2.0
        elif m.align == "right":
            gx = px - group_w + 6.0
        else:
            gx = px - 6.0
        gx = max(float(pad_x), min(gx, float(W - pad_x) - group_w))
        col = t["blue"] if m.is_app_store else t["pin_text"]
        lcol = t["blue"] if m.is_app_store else t["pin_line"]
        dcol = t["blue"] if m.is_app_store else t["accent"]
        pop_delay = 0.25 + (wi / max(1, n_weeks)) * 2.2
        title_suffix = f"Open on {m.link_kind}" if (interactive and m.url and m.link_kind) else m.date[:7]
        pins_svg.append(
            build_pin(
                px=px,
                py=py,
                gx=gx,
                ly=float(m.lane_y),
                text_w=m.est_text_w,
                slug=m.slug,
                label=m.label,
                title_text=f"{m.label} ({title_suffix})",
                col=col,
                lcol=lcol,
                dcol=dcol,
                pop_delay=pop_delay,
                url=m.url,
                is_store=m.is_app_store,
                link_kind=m.link_kind,
            )
        )

    leg_y = grid_y + 7 * step + 32
    legend = (
        f'<text x="{pad_x}" y="{leg_y}" class="lbl">Private &amp; public repos · {range_label}</text>'
        f'<circle cx="{W - pad_x - 178}" cy="{leg_y - 3.5}" r="3" fill="{t["blue"]}"/>'
        f'<text x="{W - pad_x - 171}" y="{leg_y}" class="lbl">App Store</text>'
        f'<circle cx="{W - pad_x - 104}" cy="{leg_y - 3.5}" r="3" fill="{t["accent"]}"/>'
        f'<text x="{W - pad_x - 97}" y="{leg_y}" class="lbl">Project milestone</text>'
    )

    if interactive:
        p = f"#{uid} "
        style_css = f"""{p}text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}}
{p}.kv{{font-size:16px;font-weight:700;fill:{t["text"]}}}
{p}.ka{{fill:{t["accent"]}}}
{p}.kl{{font-size:10px;font-weight:500;fill:{t["muted"]};text-transform:uppercase;letter-spacing:.4px}}
{p}.lbl{{font-size:9.5px;fill:{t["muted"]}}}
{p}.pin{{font-size:9.5px;font-weight:500}}
{p}.ed{{animation:bc-{mode} 2.6s ease-in-out infinite}}
{p}.pin-link{{cursor:pointer;outline:none}}
{p}.pin-pill{{stroke-width:0.9;transition:fill .15s ease,stroke .15s ease}}
{p}.pin-link--store .pin-pill{{fill:{t["store_pill_bg"]};stroke:{t["store_pill_stroke"]}}}
{p}.pin-link--store:hover .pin-pill,{p}.pin-link--store:focus-visible .pin-pill{{fill:{t["store_pill_hover_bg"]};stroke:{t["store_pill_hover_stroke"]}}}
{p}.pin-link--repo .pin-pill{{fill:{t["repo_pill_bg"]};stroke:{t["repo_pill_stroke"]}}}
{p}.pin-link--repo:hover .pin-pill,{p}.pin-link--repo:focus-visible .pin-pill{{fill:{t["repo_pill_hover_bg"]};stroke:{t["repo_pill_hover_stroke"]}}}
{p}.pin-link:focus-visible .pin-pill{{stroke:{t["focus"]};stroke-width:1.5}}
{p}.pin-link:hover .pin,{p}.pin-link:focus-visible .pin{{text-decoration:underline}}
{p}.pin-link:hover line,{p}.pin-link:focus-visible line{{opacity:1;stroke-width:1.4}}
{p}.pin-link:hover circle,{p}.pin-link:focus-visible circle{{r:3.5}}
@keyframes bc-{mode}{{0%,100%{{r:3.5;opacity:.9}}50%{{r:6.5;opacity:.2}}}}
@media (prefers-reduced-motion:reduce){{{p}.ed{{animation:none}}}}"""
        svg_open = (
            f'<svg id="{uid}" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" '
            f'role="group" aria-label="Wes Keetch 12-month shipping timeline: {total:,} contributions and {cur_streak}-day streak">'
        )
        area_cls = ""
        line_cls = ""
    else:
        style_css = f"""text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}}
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
@media (prefers-reduced-motion:reduce){{.vl{{stroke-dashoffset:0;animation:none}}.va,.cr,.cs,.pp{{opacity:1;animation:none!important}}.ed{{animation:none}}}}"""
        svg_open = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" '
            f'role="img" aria-label="Wes Keetch 12-month shipping timeline: {total:,} contributions and {cur_streak}-day streak">'
        )
        area_cls = ' class="va"'
        line_cls = ' class="vl"'

    return f'''{svg_open}
<defs><linearGradient id="ag-{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="{t["accent"]}" stop-opacity="0.32"/><stop offset="100%" stop-color="{t["accent"]}" stop-opacity="0.02"/></linearGradient></defs>
<style>
{style_css}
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
<path d="{area_d}" fill="url(#ag-{uid})"{area_cls}/>
<path d="{line_d}" fill="none" stroke="{t["accent"]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"{line_cls}/>
{"".join(pins_svg)}
<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3.5" fill="{t["accent"]}" class="ed"/>
<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="3" fill="{t["accent"]}"/>
{"".join(rects)}
{"".join(m_svg)}
{legend}
</svg>
'''


def render_index_html(dark_svg: str, light_svg: str, icon_uris: dict[str, str]) -> str:
    seen_slugs: set[str] = set()
    link_items = []
    for m in MILESTONES:
        if not m.url or m.slug in seen_slugs:
            continue
        seen_slugs.add(m.slug)
        badge_cls = "chip__kind--store" if m.is_app_store else "chip__kind--repo"
        name = escape(m.card_name or m.label)
        kind = escape(m.link_kind)
        href = escape(m.url, quote=True)
        link_items.append(
            f'<li><a class="chip" href="{href}" target="_blank" rel="noopener noreferrer">'
            f'<img src="{icon_uris[m.slug]}" alt="" width="18" height="18">'
            f'<span class="chip__name">{name}</span>'
            f'<span class="chip__kind {badge_cls}">{kind}</span>'
            f"</a></li>"
        )

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>Wes Keetch — 12-Month Shipping Timeline</title>
<meta name="description" content="Interactive 12-month shipping timeline and contribution heatmap for Wes Keetch.">
<meta name="theme-color" content="{THEMES["light"]["page_bg"]}" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="{THEMES["dark"]["page_bg"]}" media="(prefers-color-scheme: dark)">
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  :root {{
    color-scheme: light dark;
    --page-bg: {THEMES["light"]["page_bg"]};
    --card-bg: {THEMES["light"]["bg"]};
    --border: {THEMES["light"]["border"]};
    --text: {THEMES["light"]["text"]};
    --muted: {THEMES["light"]["muted"]};
    --blue: {THEMES["light"]["blue"]};
    --accent: {THEMES["light"]["accent"]};
    --chip-hover: rgba(9, 105, 218, 0.08);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --page-bg: {THEMES["dark"]["page_bg"]};
      --card-bg: {THEMES["dark"]["bg"]};
      --border: {THEMES["dark"]["border"]};
      --text: {THEMES["dark"]["text"]};
      --muted: {THEMES["dark"]["muted"]};
      --blue: {THEMES["dark"]["blue"]};
      --accent: {THEMES["dark"]["accent"]};
      --chip-hover: rgba(88, 166, 255, 0.12);
    }}
  }}
  body {{
    margin: 0;
    background: var(--page-bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 32px 16px 40px;
  }}
  main {{
    width: 100%;
    max-width: 920px;
  }}
  .top {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }}
  h1 {{
    margin: 0;
    font-size: 16px;
    font-weight: 600;
  }}
  .hint {{
    margin: 0;
    font-size: 13px;
    color: var(--muted);
  }}
  .chart-scroll {{
    width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    border-radius: 12px;
  }}
  .chart-slot {{
    line-height: 0;
    min-width: 680px;
  }}
  .chart-slot svg {{
    display: block;
    width: 100%;
    height: auto;
  }}
  .chart-slot--dark {{ display: none; }}
  .chart-slot--light {{ display: block; }}
  @media (prefers-color-scheme: dark) {{
    .chart-slot--dark {{ display: block; }}
    .chart-slot--light {{ display: none; }}
  }}
  .links {{
    list-style: none;
    margin: 14px 0 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }}
  .chip {{
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 6px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--card-bg);
    color: var(--text);
    text-decoration: none;
    font-size: 13px;
    font-weight: 500;
    transition: border-color .15s ease, background-color .15s ease;
  }}
  .chip:hover, .chip:focus-visible {{
    border-color: var(--blue);
    background: var(--chip-hover);
  }}
  .chip:focus-visible {{
    outline: 2px solid var(--blue);
    outline-offset: 2px;
  }}
  .chip img {{
    border-radius: 4px;
    display: block;
  }}
  .chip__kind {{
    font-size: 11px;
    font-weight: 500;
    color: var(--muted);
  }}
  .chip__kind--store {{
    color: var(--blue);
  }}
  .chip__kind--repo {{
    color: var(--accent);
  }}
  footer {{
    margin-top: 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    font-size: 13px;
    color: var(--muted);
  }}
  footer nav {{
    display: flex;
    gap: 14px;
    flex-wrap: wrap;
  }}
  footer a {{
    color: var(--blue);
    text-decoration: none;
  }}
  footer a:hover, footer a:focus-visible {{
    text-decoration: underline;
  }}
</style>
</head>
<body>
<main>
  <header class="top">
    <h1>Wes Keetch</h1>
    <p class="hint">Click any outlined app on the timeline or below to open its App Store or GitHub page.</p>
  </header>
  <div class="chart-scroll">
    <div class="chart-slot chart-slot--dark">{dark_svg}</div>
    <div class="chart-slot chart-slot--light">{light_svg}</div>
  </div>
  <ul class="links" aria-label="App links">
    {"".join(link_items)}
  </ul>
  <footer>
    <nav aria-label="Profile links">
      <a href="https://github.com/weskcode" rel="noopener noreferrer">&larr; GitHub profile</a>
      <a href="https://weskcode.github.io/littlelink/" rel="noopener noreferrer">All apps</a>
    </nav>
    <span>Static HTML · Zero scripts · No tracking</span>
  </footer>
</main>
</body>
</html>
'''


def main() -> None:
    cal = fetch_calendar()
    icon_uris = load_icon_data_uris()
    for mode in ("dark", "light"):
        svg = render_svg(cal, mode, icon_uris, interactive=False)
        ET.fromstring(svg)
        out = ASSETS_DIR / f"heatmap-{mode}.svg"
        out.write_text(svg, encoding="utf-8")
        print(f"Wrote {out.relative_to(ROOT)} ({len(svg.encode('utf-8')):,} bytes)")

    dark_interactive = render_svg(cal, "dark", icon_uris, interactive=True)
    light_interactive = render_svg(cal, "light", icon_uris, interactive=True)
    ET.fromstring(dark_interactive)
    ET.fromstring(light_interactive)
    index_html = render_index_html(dark_interactive, light_interactive, icon_uris)
    index_out = ROOT / "index.html"
    index_out.write_text(index_html, encoding="utf-8")
    print(f"Wrote {index_out.relative_to(ROOT)} ({len(index_html.encode('utf-8')):,} bytes)")


if __name__ == "__main__":
    main()

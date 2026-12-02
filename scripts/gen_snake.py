#!/usr/bin/env python3
"""
Generate the animated "rainbow snake" SVG used in the profile README.

The board is the real contribution calendar: 53 weeks x 7 days, coloured with
GitHub's own level palette. The snake mows the lawn row by row and every square
it crosses disappears at the exact moment the head reaches it, so it reads as
the snake actually eating your contributions.

There is no JavaScript in a GitHub README, so this is pure SVG:
  - <animateMotion> moves the head along a serpentine path, and each body
    segment repeats the same motion with a negative begin so it trails behind.
  - Each coloured cell gets an <animate> on opacity whose keyTimes encode when
    the head arrives, then it stays gone until the loop restarts.

Outputs: assets/snake-{dark,light}.svg
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import urllib.request

LOGIN = os.environ.get("GH_LOGIN", "OwenClaw")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

W = 860
PAD_X = 18
MONTH_Y = 26
Y0 = 40

CELL = 12.6
GAP = 3.0
PITCH = CELL + GAP
ROWS = 7

DUR = 28.0  # seconds for one full sweep
SEGMENTS = 12

MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

THEMES = {
    "dark": {
        "panel": "#0f141b",
        "edge": "#30363d",
        "label": "#6e7681",
        "cells": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
        "sat": "92%",
        "lit": "63%",
        "accent": "#22d3ee",
    },
    "light": {
        "panel": "#ffffff",
        "edge": "#d1d9e0",
        "label": "#818b98",
        "cells": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        "sat": "84%",
        "lit": "50%",
        "accent": "#0891b2",
    },
}

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# --------------------------------------------------------------------------- #
# data
# --------------------------------------------------------------------------- #
def fetch_calendar() -> tuple[dict, int, int]:
    gql = """
    query($login:String!) {
      user(login:$login) {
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
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{LOGIN}-snake"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(
        f"{API}/graphql",
        data=json.dumps({"query": gql, "variables": {"login": LOGIN}}).encode(),
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        user = json.load(resp)["data"]["user"]

    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"]

    grid: dict[tuple[int, int], tuple[int, int, str]] = {}
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            dt = datetime.date.fromisoformat(day["date"])
            row = (dt.weekday() + 1) % 7  # GitHub weeks start on Sunday
            grid[(col, row)] = (
                LEVELS.get(day["contributionLevel"], 0),
                day["contributionCount"],
                day["date"],
            )

    return grid, len(weeks), cal["totalContributions"]


# --------------------------------------------------------------------------- #
# geometry
# --------------------------------------------------------------------------- #
def build_path(cols: int) -> tuple[str, float]:
    """Serpentine path through every cell centre; returns (d, total length)."""
    x_left = PAD_X + CELL / 2
    x_right = PAD_X + (cols - 1) * PITCH + CELL / 2
    parts = [f"M{x_left:.2f} {Y0 + CELL / 2:.2f}"]
    for row in range(ROWS):
        y = Y0 + row * PITCH + CELL / 2
        if row:
            parts.append(f"V{y:.2f}")
        target = x_right if row % 2 == 0 else x_left
        parts.append(f"H{target:.2f}")
    total = (ROWS - 1) * cols * PITCH + (cols - 1) * PITCH
    return " ".join(parts), total


def cell_time(col: int, row: int, cols: int, total: float) -> float:
    """Moment (0..1) at which the head crosses this cell."""
    row_start = row * cols * PITCH
    offset = col * PITCH if row % 2 == 0 else (cols - 1 - col) * PITCH
    return (row_start + offset) / total


def hue(i: int) -> float:
    return (330 - i * (360.0 / SEGMENTS)) % 360


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #
def render(theme: str, grid: dict, cols: int) -> str:
    t = THEMES[theme]
    path_d, total = build_path(cols)
    grid_h = ROWS * PITCH - GAP
    height = round(Y0 + grid_h + 28)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}"'
        f' viewBox="0 0 {W} {height}" role="img"'
        f' aria-label="An animated rainbow snake eating a contribution graph">',
        "  <title>rainbow snake — eating the contribution graph</title>",
        "  <defs>",
        '    <filter id="head-glow" x="-140%" y="-140%" width="380%" height="380%">',
        '      <feGaussianBlur stdDeviation="3" result="b"/>',
        '      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>',
        "    </filter>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{W}" height="{height}" rx="10" fill="{t["panel"]}"/>',
        f'  <rect x="0.5" y="0.5" width="{W - 1}" height="{height - 1}" rx="10"'
        f' fill="none" stroke="{t["edge"]}"/>',
    ]

    # ---- month labels -----------------------------------------------------
    last_month = None
    last_label_col = -99
    for col in range(cols):
        dates = sorted(grid[(col, r)][2] for r in range(ROWS) if (col, r) in grid)
        if not dates:
            continue
        month = datetime.date.fromisoformat(dates[0]).month
        # Skip a label when it would collide with the previous one.
        if month != last_month and col - last_label_col >= 3:
            last_month = month
            last_label_col = col
            out.append(
                f'  <text x="{PAD_X + col * PITCH:.1f}" y="{MONTH_Y}" font-family="{MONO}"'
                f' font-size="9" letter-spacing="1.4" fill="{t["label"]}">{MONTHS[month - 1]}</text>'
            )

    # ---- cells ------------------------------------------------------------
    out.append("  <g>")
    for row in range(ROWS):
        for col in range(cols):
            x = PAD_X + col * PITCH
            y = Y0 + row * PITCH
            level = grid.get((col, row), (0, 0))[0]
            rect = (
                f'  <rect x="{x:.1f}" y="{y:.1f}" width="{CELL}" height="{CELL}" rx="2.5"'
                f' fill="{t["cells"][level]}"'
            )
            if level == 0:
                out.append(rect + "/>")
                continue
            # Eat exactly when the head arrives, stay gone until the loop wraps.
            hit = cell_time(col, row, cols, total)
            t0 = max(hit, 0.0006)
            t1 = min(t0 + 0.004, 0.9995)
            out.append(
                rect
                + f'><animate attributeName="opacity" values="1;1;0;0"'
                f' keyTimes="0;{t0:.5f};{t1:.5f};1" dur="{DUR}s"'
                f' repeatCount="indefinite"/></rect>'
            )
    out.append("  </g>")

    # ---- autoplay hint ----------------------------------------------------
    out.append(
        f'  <text x="{W - PAD_X}" y="{height - 11}" text-anchor="end" font-family="{MONO}"'
        f' font-size="8.5" letter-spacing="2.2" fill="{t["label"]}">AUTOPLAY</text>'
    )
    out.append(
        f'  <circle cx="{W - PAD_X - 71}" cy="{height - 14}" r="2.6" fill="{t["accent"]}">'
        f'<animate attributeName="opacity" values="1;1;.15;.15;1"'
        f' keyTimes="0;.45;.5;.95;1" dur="{DUR / 7:.2f}s" repeatCount="indefinite"/></circle>'
    )

    # ---- snake ------------------------------------------------------------
    seg_delay = PITCH / (total / DUR)
    out.append("  <g>")
    for i in range(SEGMENTS - 1, -1, -1):
        size = CELL + 1.4 if i == 0 else round(CELL - (i / SEGMENTS) * 2.6, 2)
        half = size / 2
        rx = 4 if i == 0 else 3
        # Negative begin = "already running"; subtracting a full cycle makes the
        # segment lag the head instead of racing ahead of it.
        delay = 0.0 if i == 0 else DUR - i * seg_delay
        fill = f'hsl({hue(i):.1f} {t["sat"]} {t["lit"]})'
        opacity = round(max(0.78, 1 - i * 0.015), 3)
        glow = ' filter="url(#head-glow)"' if i == 0 else ""
        out.append(
            f'  <rect x="{-half:.2f}" y="{-half:.2f}" width="{size}" height="{size}"'
            f' rx="{rx}" fill="{fill}" opacity="{opacity}"{glow}>'
            f'<animateMotion dur="{DUR}s" repeatCount="indefinite"'
            f' begin="-{delay:.3f}s" path="{path_d}"/></rect>'
        )
    out.append("  </g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> int:
    if not TOKEN:
        print("warning: no GITHUB_TOKEN, unauthenticated requests are rate limited", file=sys.stderr)

    grid, cols, total_contrib = fetch_calendar()
    os.makedirs(ASSETS, exist_ok=True)

    for theme in ("dark", "light"):
        path = os.path.join(ASSETS, f"snake-{theme}.svg")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(render(theme, grid, cols))
        print("wrote", os.path.relpath(path, ROOT))

    filled = sum(1 for cell in grid.values() if cell[0] > 0)
    print(f"weeks={cols} cells={len(grid)} coloured={filled} total_contributions={total_contrib}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

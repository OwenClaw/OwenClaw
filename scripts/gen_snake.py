#!/usr/bin/env python3
"""
Generate the animated "rainbow snake" SVG used in the profile README.

The board is the real contribution calendar: 53 weeks x 7 days, coloured with
GitHub's own level palette. The snake follows a random Hamiltonian path (it
visits every cell exactly once, but the route wanders instead of mowing rows)
and every square disappears at the exact moment the head reaches it, so it
reads as the snake actually eating your contributions. The route is generated
under a turn budget, so it travels in long straight runs rather than wiggling
at every cell.

There is no JavaScript in a GitHub README, so this is pure SVG:
  - <animateMotion> moves the head along the path, and each body segment
    repeats the same motion with a negative begin so it trails behind.
  - Each coloured cell gets an <animate> on opacity whose keyTimes encode when
    the head arrives, then it stays gone until the loop restarts.

Speed is a constant cells-per-second, not a constant lap time: the lap duration
is derived from the route length. That keeps the head at a steady, even pace
(the motion is explicitly `paced`, i.e. constant distance per second) and means
a longer calendar does not quietly make the snake faster.

The route is seeded from the contribution data itself, so:
  - same data  -> same route  -> the daily job produces no diff, no empty commit
  - new data   -> new route   -> the layout refreshes on its own

Outputs: assets/snake-{dark,light}.svg
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import random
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

# Speed is expressed as cells per second rather than as a total duration: the
# route length changes when the calendar changes (a new week adds 7 cells), and
# a fixed duration would make the snake speed up silently. 5 cells/s is about
# 78 px/s here — a readable crawl instead of a blur.
CELLS_PER_SEC = 5.0
SEGMENTS = 12
BACKBITE_PASSES = 40  # randomisation effort; too low leaves long straight runs

# How twisty the route is allowed to be, as direction changes per 100 cells.
# A fully random Hamiltonian path turns roughly every second cell (185 turns
# over 370 steps), which reads as a jittery scribble rather than a snake
# travelling. 16 keeps long straight sweeps with the occasional tight corner:
# still visibly a maze, no longer row-by-row.
TURNS_PER_100_CELLS = 20.0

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
# route: random Hamiltonian path over the grid
# --------------------------------------------------------------------------- #
def seed_from(grid: dict) -> int:
    """Stable seed: same contributions -> same route."""
    # Only the *positions* of contributed days matter: a day going from 2 to 5
    # commits should not reshuffle the route, but a new green square should.
    payload = ",".join(
        f"{c}:{r}" for (c, r) in sorted(grid) if grid[(c, r)][0] > 0
    )
    return int(hashlib.sha1(payload.encode()).hexdigest()[:12], 16)


def count_turns(path: list[tuple[int, int]]) -> int:
    n = 0
    for i in range(1, len(path) - 1):
        a, b, c = path[i - 1], path[i], path[i + 1]
        if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
            n += 1
    return n


def build_route(cols: int, rows: int, seed: int) -> list[tuple[int, int]]:
    """
    Random Hamiltonian path over the grid, with a bounded number of turns.

    Start from a serpentine sweep (which is guaranteed Hamiltonian and has only
    rows-1 turns) and apply random "backbite" moves: grab one endpoint, step to
    a random neighbour that is already on the path, and reverse the tail behind
    it. That keeps the path Hamiltonian while scrambling it away from row order.

    A move is only taken while the total turn count stays inside the budget.
    Unbounded backbite turns at nearly every cell, which looks like a scribble
    instead of something crawling; the budget keeps long straight runs without
    collapsing back to a plain row sweep. Reversing the tail does not change the
    number of turns inside it, so the delta only involves the four junctions at
    the cut and the two ends.
    """
    rng = random.Random(seed)

    path: list[tuple[int, int]] = []
    for r in range(rows):
        cols_range = range(cols) if r % 2 == 0 else range(cols - 1, -1, -1)
        path.extend((c, r) for c in cols_range)

    n = len(path) - 1
    budget = round(len(path) * TURNS_PER_100_CELLS / 100)
    turns = count_turns(path)
    steps = ((1, 0), (-1, 0), (0, 1), (0, -1))

    def at(i: int, k: int) -> tuple[int, int]:
        """Random access into the path *after* a backbite at k."""
        return path[i] if i <= k else path[n - i + k + 1]

    def is_turn(get, i: int) -> int:
        if i <= 0 or i >= n:
            return 0  # endpoints have no incoming/outgoing pair
        a, b, c = get(i - 1), get(i), get(i + 1)
        return 0 if (b[0] - a[0], b[1] - a[1]) == (c[0] - b[0], c[1] - b[1]) else 1

    for _ in range((n + 1) * BACKBITE_PASSES):
        if rng.random() < 0.5:
            path.reverse()  # flipping the whole path costs no turns

        tail = path[n]
        prev = path[n - 1]
        options = [
            (tail[0] + dx, tail[1] + dy)
            for dx, dy in steps
            if 0 <= tail[0] + dx < cols
            and 0 <= tail[1] + dy < rows
            and (tail[0] + dx, tail[1] + dy) != prev
        ]
        if not options:
            continue

        target = rng.choice(options)
        k = path.index(target)
        affected = {k, k + 1, n - 1, n}
        old = sum(is_turn(lambda j: path[j], i) for i in affected)
        new = sum(is_turn(lambda j: at(j, k), i) for i in affected)

        if turns - old + new <= budget:
            path[k + 1 :] = path[k + 1 :][::-1]
            turns += new - old

    return path


def centre(cell: tuple[int, int]) -> tuple[float, float]:
    c, r = cell
    return PAD_X + c * PITCH + CELL / 2, Y0 + r * PITCH + CELL / 2


def path_to_d(route: list[tuple[int, int]]) -> str:
    """Axis-aligned polyline through every cell centre."""
    x, y = centre(route[0])
    parts = [f"M{x:.2f} {y:.2f}"]
    prev = route[0]
    for cell in route[1:]:
        x, y = centre(cell)
        parts.append(f"H{x:.2f}" if cell[1] == prev[1] else f"V{y:.2f}")
        prev = cell
    return " ".join(parts)


def hue(i: int) -> float:
    return (330 - i * (360.0 / SEGMENTS)) % 360


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #
def render(theme: str, grid: dict, cols: int, route: list, path_d: str, dur: float) -> str:
    t = THEMES[theme]
    grid_h = ROWS * PITCH - GAP
    height = round(Y0 + grid_h + 28)
    order = {cell: i for i, cell in enumerate(route)}
    span = max(len(route) - 1, 1)
    # One segment trails the head by exactly one cell. The path is paced, so a
    # cell of arc length is worth dur/span seconds — constant, by construction.
    seg_delay = dur / span
    blink = 2.8  # independent of dur, so a slower snake does not blink in slow-mo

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
        # Growth is driven by CSS rather than SMIL: on GitHub's page the SMIL
        # <animate> on opacity did not stay in step with <animateMotion>, leaving
        # the body visibly detached at the start of every loop. CSS animations
        # are a separate engine and start with the image, so they stay in sync.
        "  <style>",
        # Fade-in is expressed in seconds and converted to a percentage so it
        # stays a quick 0.22s pop regardless of how long one lap takes.
        f"    @keyframes grow {{ 0% {{ opacity: 0 }} {100 * 0.22 / dur:.4f}% {{ opacity: 1 }} 100% {{ opacity: 1 }} }}",
        f"    .sg {{ animation: grow {dur}s linear infinite backwards; }}",
    ]
    for i in range(1, SEGMENTS):
        out.append(f"    .sg{i} {{ animation-delay: {i * seg_delay:.3f}s }}")
    out += [
        "  </style>",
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
            level = grid.get((col, row), (0, 0, ""))[0]
            rect = (
                f'  <rect x="{x:.1f}" y="{y:.1f}" width="{CELL}" height="{CELL}" rx="2.5"'
                f' fill="{t["cells"][level]}"'
            )
            if level == 0:
                out.append(rect + "/>")
                continue
            # Eat exactly when the head arrives, stay gone until the loop wraps.
            hit = order.get((col, row), span) / span
            t0 = min(max(hit, 0.0006), 0.997)
            t1 = min(t0 + 0.003, 0.9999)
            out.append(
                rect
                + f'><animate attributeName="opacity" values="1;1;0;0"'
                f' keyTimes="0;{t0:.5f};{t1:.5f};1" dur="{dur}s"'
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
        f' keyTimes="0;.45;.5;.95;1" dur="{blink}s" repeatCount="indefinite"/></circle>'
    )

    # ---- snake ------------------------------------------------------------
    out.append("  <g>")
    for i in range(SEGMENTS - 1, -1, -1):
        size = CELL + 1.4 if i == 0 else round(CELL - (i / SEGMENTS) * 2.6, 2)
        half = size / 2
        rx = 4 if i == 0 else 3
        # Negative begin = "already running"; subtracting a full cycle makes the
        # segment lag the head instead of racing ahead of it.
        delay = 0.0 if i == 0 else dur - i * seg_delay
        fill = f'hsl({hue(i):.1f} {t["sat"]} {t["lit"]})'
        opacity = round(max(0.78, 1 - i * 0.015), 3)
        glow = ' filter="url(#head-glow)"' if i == 0 else ""
        # A Hamiltonian path's two ends are nowhere near each other, so a segment
        # wrapped to "before the start" would float detached from the head. Hide
        # it until the head has actually reached that point: the snake then grows
        # out of its head instead of appearing split.
        if i == 0:
            cls, style = "", ""
        else:
            cls = f' class="sg sg{i}"'
            style = f' style="opacity:{opacity}"'
        out.append(
            f'  <rect x="{-half:.2f}" y="{-half:.2f}" width="{size}" height="{size}"'
            f' rx="{rx}" fill="{fill}"{cls}{style}{glow}>'
            # calcMode="paced" is the SVG default, but say it out loud: it is
            # what makes the head travel at a constant distance per second
            # instead of easing between keyframes, and the cell-eating keyTimes
            # below assume exactly that.
            f'<animateMotion dur="{dur}s" repeatCount="indefinite" calcMode="paced"'
            f' begin="-{delay:.3f}s" path="{path_d}"/></rect>'
        )
    out.append("  </g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> int:
    if not TOKEN:
        print("warning: no GITHUB_TOKEN, unauthenticated requests are rate limited", file=sys.stderr)

    grid, cols, total_contrib = fetch_calendar()
    seed = seed_from(grid)
    route = build_route(cols, ROWS, seed)
    path_d = path_to_d(route)

    # Sanity: the route must cover the whole rectangle exactly once. The
    # calendar itself can be a few days short (partial first/last week), those
    # cells simply render as empty and never animate.
    assert len(set(route)) == len(route) == cols * ROWS, "route is not Hamiltonian"
    for a, b in zip(route, route[1:]):
        assert abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1, f"route jumps {a} -> {b}"

    steps = len(route) - 1
    dur = round(steps / CELLS_PER_SEC, 1)

    os.makedirs(ASSETS, exist_ok=True)
    for theme in ("dark", "light"):
        path = os.path.join(ASSETS, f"snake-{theme}.svg")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(render(theme, grid, cols, route, path_d, dur))
        print("wrote", os.path.relpath(path, ROOT))

    filled = sum(1 for cell in grid.values() if cell[0] > 0)
    print(
        f"weeks={cols} cells={len(grid)} coloured={filled} "
        f"total_contributions={total_contrib} seed={seed & 0xFFFFFF:06x} "
        f"route={len(route)} steps turns={count_turns(route)} "
        f"speed={CELLS_PER_SEC:g} cells/s dur={dur}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

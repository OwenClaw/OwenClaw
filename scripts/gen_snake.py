#!/usr/bin/env python3
"""
Generate the animated "rainbow snake" SVG used in the profile README.

There is no JavaScript in a GitHub README, so the game plays itself: a snake
follows a closed path with <animateMotion>, every body segment trailing the head
by a fixed delay. Food dots sit on the path and pop at the exact moment the head
reaches them, so it reads as an actual game being played.

Outputs: assets/snake-{dark,light}.svg
"""

from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

W, H = 860, 200
DUR = 10.0  # seconds per loop
SEGMENTS = 15
SPACING = 18.0  # user units between segment centres

# Closed loop through the board: right, down, right, down, all the way back, up.
PATH_D = "M60 70 H500 V110 H800 V150 H60 Z"
PATH_LEN = 440 + 40 + 300 + 40 + 740 + 80  # 1640

SPEED = PATH_LEN / DUR
SEG_DELAY = SPACING / SPEED

# (x, y, distance along the path) — food the snake eats.
FOOD = [
    (280, 70, 220),
    (650, 110, 630),
    (300, 150, 1280),
]

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

THEMES = {
    "dark": {
        "bg": "#0f141b",
        "edge": "#30363d",
        "dot": "#30363d",
        "dot_op": ".55",
        "hud": "#6e7681",
        "sat": "92%",
        "lit": "63%",
        "glow": "#22d3ee",
    },
    "light": {
        "bg": "#f6f8fa",
        "edge": "#d1d9e0",
        "dot": "#d1d9e0",
        "dot_op": ".9",
        "hud": "#818b98",
        "sat": "84%",
        "lit": "50%",
        "glow": "#0891b2",
    },
}


def hue(i: int) -> float:
    """Spread the full spectrum across the body, head to tail."""
    return (330 - i * (360.0 / SEGMENTS)) % 360


def render(theme: str) -> str:
    t = THEMES[theme]
    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}"'
        f' viewBox="0 0 {W} {H}" role="img" aria-label="An animated rainbow snake">',
        "  <title>rainbow snake — autoplay</title>",
        "  <defs>",
        '    <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">',
        f'      <circle cx="10" cy="10" r="1.1" fill="{t["dot"]}" opacity="{t["dot_op"]}"/>',
        "    </pattern>",
        '    <filter id="head-glow" x="-120%" y="-120%" width="340%" height="340%">',
        '      <feGaussianBlur stdDeviation="3.2" result="b"/>',
        '      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>',
        "    </filter>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{W}" height="{H}" rx="10" fill="{t["bg"]}"/>',
        f'  <rect x="0" y="0" width="{W}" height="{H}" rx="10" fill="url(#grid)"/>',
        f'  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10"'
        f' fill="none" stroke="{t["edge"]}"/>',
        "",
        "  <!-- HUD -->",
        f'  <text x="40" y="32" font-family="{MONO}" font-size="9" letter-spacing="2.4"'
        f' fill="{t["hud"]}">SNAKE.EXE</text>',
        f'  <text x="820" y="32" text-anchor="end" font-family="{MONO}" font-size="9"'
        f' letter-spacing="2.4" fill="{t["hud"]}">AUTOPLAY</text>',
        f'  <circle cx="742" cy="28.5" r="3" fill="{t["glow"]}">',
        '    <animate attributeName="opacity" values="1;1;.15;.15;1" keyTimes="0;.45;.5;.95;1"'
        f' dur="{DUR / 5:.2f}s" repeatCount="indefinite"/>',
        "  </circle>",
        "",
        "  <!-- food -->",
    ]

    for x, y, dist in FOOD:
        hit = dist / PATH_LEN
        gone = min(hit + 0.012, 0.999)
        out.append(
            f'  <circle cx="{x}" cy="{y}" r="4" fill="{t["glow"]}" opacity=".9">'
            f'<animate attributeName="r" values="4;4;11;11" keyTimes="0;{hit:.4f};{gone:.4f};1"'
            f' dur="{DUR}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values=".9;.9;0;0" keyTimes="0;{hit:.4f};{gone:.4f};1"'
            f' dur="{DUR}s" repeatCount="indefinite"/></circle>'
        )

    out += ["", "  <!-- snake: tail first so the head paints on top -->"]

    for i in range(SEGMENTS - 1, -1, -1):
        # Taper towards the tail instead of fading: opacity fades turn saturated
        # yellows muddy against the dark board.
        size = 18 if i == 0 else round(16 - (i / SEGMENTS) * 3.4, 1)
        half = size / 2
        rx = 5 if i == 0 else 4
        # Negative begin = "already running for a while". To trail the head we
        # start it almost a full cycle ago, so (t + DUR - i*delay) % DUR == t - i*delay.
        delay = 0.0 if i == 0 else DUR - i * SEG_DELAY
        fill = f'hsl({hue(i):.1f} {t["sat"]} {t["lit"]})'
        opacity = round(max(0.78, 1 - i * 0.015), 3)
        glow = ' filter="url(#head-glow)"' if i == 0 else ""
        out.append(
            f'  <rect x="{-half:.1f}" y="{-half:.1f}" width="{size}" height="{size}" rx="{rx}"'
            f' fill="{fill}" opacity="{opacity}"{glow}>'
            f'<animateMotion dur="{DUR}s" repeatCount="indefinite"'
            f' begin="-{delay:.3f}s" path="{PATH_D}"/></rect>'
        )

    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> int:
    os.makedirs(ASSETS, exist_ok=True)
    for theme in ("dark", "light"):
        path = os.path.join(ASSETS, f"snake-{theme}.svg")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(render(theme))
        print("wrote", os.path.relpath(path, ROOT))
    print(f"path={PATH_LEN} speed={SPEED:.1f}u/s seg-delay={SEG_DELAY:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

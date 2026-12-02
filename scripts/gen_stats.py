#!/usr/bin/env python3
"""
Generate self-hosted stats SVGs for the OwenClaw profile README.

Why self-hosted: every third-party badge service used before has either been
rate-limited (github-readme-stats → 503), paywalled (activity-graph → 402) or
is unreachable from mainland China (*.vercel.app). SVG files committed to this
repo are served by GitHub's own CDN, so they cannot rot.

Outputs (both themes, consumed via <picture> in README.md):
  assets/metrics-{dark,light}.svg
  assets/langs-{dark,light}.svg

Requires a token with read access to public data (GITHUB_TOKEN is enough).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

LOGIN = os.environ.get("GH_LOGIN", "OwenClaw")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

THEMES = {
    "dark": {
        "chip": "#161b22",
        "line": "#30363d",
        "fg": "#e6edf3",
        "muted": "#8b949e",
        "dim": "#6e7681",
    },
    "light": {
        "chip": "#f6f8fa",
        "line": "#d1d9e0",
        "fg": "#1f2328",
        "muted": "#59636e",
        "dim": "#818b98",
    },
}

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,monospace"

# GitHub linguist colours for the languages that actually show up here.
LANG_COLORS = {
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "MDX": "#fcb32c",
    "CSS": "#563d7c",
    "SCSS": "#c6538c",
    "HTML": "#e34c26",
    "Shell": "#89e051",
    "Python": "#3572a5",
    "Rust": "#dea584",
    "Astro": "#ff5a03",
    "Nix": "#7e7eff",
    "Dockerfile": "#384d54",
    "PowerShell": "#012456",
    "Vue": "#41b883",
    "Go": "#00add8",
}
FALLBACK_COLOR = "#8b949e"


# --------------------------------------------------------------------------- #
# GitHub API
# --------------------------------------------------------------------------- #
def _call(url: str, payload: dict | None = None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{LOGIN}-profile-stats",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.load(resp)


def fetch_stats() -> dict:
    gql = """
    query($login:String!) {
      user(login:$login) {
        followers { totalCount }
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
        }
        repositories(first:100, ownerAffiliations:OWNER, isFork:false, privacy:PUBLIC) {
          nodes {
            languages(first:20, orderBy:{field:SIZE, direction:DESC}) {
              edges { size node { name } }
            }
          }
        }
      }
    }
    """
    data = _call(f"{API}/graphql", {"query": gql, "variables": {"login": LOGIN}})["data"]["user"]

    totals: dict[str, int] = {}
    for repo in data["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            totals[name] = totals.get(name, 0) + int(edge["size"])

    contrib = data["contributionsCollection"]
    return {
        "commits": contrib["totalCommitContributions"],
        "reviews": contrib["totalPullRequestContributions"] + contrib["totalIssueContributions"],
        "repos": len(data["repositories"]["nodes"]),
        "followers": data["followers"]["totalCount"],
        "languages": totals,
    }


# --------------------------------------------------------------------------- #
# SVG rendering
# --------------------------------------------------------------------------- #
def _fmt(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n / 1_000:.1f}k".replace(".0k", "k")
    return str(n)


def render_metrics(stats: dict, theme: str) -> str:
    t = THEMES[theme]
    cells = [
        ("COMMITS / YEAR", _fmt(stats["commits"])),
        ("PUBLIC REPOS", _fmt(stats["repos"])),
        ("PRS + ISSUES", _fmt(stats["reviews"])),
        ("FOLLOWERS", _fmt(stats["followers"])),
    ]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="860" height="72" viewBox="0 0 860 72"'
        ' role="img" aria-label="GitHub stats">',
        "  <title>commits / repos / PRs + issues / followers</title>",
    ]
    for i, (label, value) in enumerate(cells):
        x = i * 218
        parts.append(
            f'  <rect x="{x + 0.5}" y="0.5" width="205" height="71" rx="9"'
            f' fill="{t["chip"]}" stroke="{t["line"]}"/>'
        )
        parts.append(
            f'  <text x="{x + 18}" y="29" font-family="{MONO}" font-size="9.5"'
            f' letter-spacing="1.7" fill="{t["dim"]}">{label}</text>'
        )
        parts.append(
            f'  <text x="{x + 18}" y="58" font-family="{SANS}" font-size="24"'
            f' font-weight="600" fill="{t["fg"]}">{value}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_langs(stats: dict, theme: str) -> str:
    t = THEMES[theme]
    total = sum(stats["languages"].values()) or 1
    ranked = sorted(stats["languages"].items(), key=lambda kv: kv[1], reverse=True)

    top = ranked[:3]
    other = sum(size for _, size in ranked[3:])

    slices: list[tuple[str, float, str]] = []
    for name, size in top:
        slices.append((name, size / total * 100, LANG_COLORS.get(name, FALLBACK_COLOR)))
    if other:
        slices.append(("Other", other / total * 100, FALLBACK_COLOR))

    # Percentages rounded so they always sum to 100.
    pcts = [round(pct) for _, pct, _ in slices]
    drift = 100 - sum(pcts)
    if pcts:
        pcts[0] += drift

    width = 860.0
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="860" height="42" viewBox="0 0 860 42"'
        ' role="img" aria-label="Language breakdown">',
        "  <title>Languages by code volume</title>",
        '  <defs><clipPath id="bar"><rect x="0" y="0" width="860" height="8" rx="4"/></clipPath></defs>',
        '  <g clip-path="url(#bar)">',
    ]

    cursor = 0.0
    for (name, pct, color), shown in zip(slices, pcts):
        seg = width * pct / 100.0
        parts.append(
            f'    <rect x="{cursor:.2f}" y="0" width="{seg:.2f}" height="8" fill="{color}"/>'
        )
        cursor += seg
    parts.append("  </g>")

    # Legend: dot + label, laid out left to right.
    x = 6.0
    for (name, _pct, color), shown in zip(slices, pcts):
        text = f"{name} {shown}%"
        parts.append(f'  <circle cx="{x:.1f}" cy="27" r="3" fill="{color}"/>')
        parts.append(
            f'  <text x="{x + 9:.1f}" y="31" font-family="{MONO}" font-size="10"'
            f' letter-spacing="1.1" fill="{t["muted"]}">{text}</text>'
        )
        x += 9 + len(text) * 7.2 + 20
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# --------------------------------------------------------------------------- #
def write_if_changed(path: str, content: str) -> bool:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            if fh.read() == content:
                return False
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    return True


def main() -> int:
    if not TOKEN:
        print("warning: no GITHUB_TOKEN, unauthenticated requests are rate limited", file=sys.stderr)

    stats = fetch_stats()
    os.makedirs(ASSETS, exist_ok=True)

    changed = []
    for theme in ("dark", "light"):
        for name, renderer in (("metrics", render_metrics), ("langs", render_langs)):
            path = os.path.join(ASSETS, f"{name}-{theme}.svg")
            if write_if_changed(path, renderer(stats, theme)):
                changed.append(os.path.relpath(path, ROOT))

    print(
        f"commits={stats['commits']} repos={stats['repos']} "
        f"prs+issues={stats['reviews']} followers={stats['followers']} "
        f"langs={len(stats['languages'])}"
    )
    print("updated: " + (", ".join(changed) if changed else "nothing (already current)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

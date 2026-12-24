"""Draws assets/stats-light.svg and assets/stats-dark.svg from live GitHub data."""

import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

LOGIN = "MithunWijayasiri"
ROOT = Path(__file__).resolve().parent.parent
HIDDEN_LANGUAGES = {"HTML", "CSS"}

QUERY = """
query($login: String!) {
  user(login: $login) {
    pullRequests(states: MERGED) { totalCount }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
      nodes {
        isFork
        isArchived
        stargazerCount
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""

THEMES = {
    "light": dict(
        bg="#b9e6d3", card="#ffffff", ink="#12352c", muted="#4b6a61", track="#dcefe7",
        hill_back="#8ed0b4", hill_front="#2f8f6b", legs="#1c1414",
        languages=["#ff4f87", "#12352c", "#ffc93d", "#2f8f6b", "#b7c9c2"],
    ),
    "dark": dict(
        bg="#12382f", card="#1d5144", ink="#f1fbf6", muted="#a9d3c4", track="#2f6b5b",
        hill_back="#2a6654", hill_front="#3f9c78", legs="#0b1a15",
        languages=["#ff6f9c", "#f1fbf6", "#ffc93d", "#57b98f", "#7fa598"],
    ),
}

FONT = TTFont(ROOT / "scripts" / "Fredoka.ttf")
CMAP = FONT.getBestCmap()
UNITS = FONT["head"].unitsPerEm
BOLD = FONT.getGlyphSet(location={"wght": 700, "wdth": 100})
BODY = FONT.getGlyphSet(location={"wght": 450, "wdth": 100})


def fetch():
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": LOGIN}}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if "errors" in body:
        raise RuntimeError(body["errors"])
    return body["data"]["user"]


def language_shares(repos):
    sizes = Counter()
    for repo in repos:
        if repo["isFork"] or repo["isArchived"]:
            continue
        for edge in repo["languages"]["edges"]:
            if edge["node"]["name"] not in HIDDEN_LANGUAGES:
                sizes[edge["node"]["name"]] += edge["size"]
    total = sum(sizes.values())
    shares = [(name, size / total) for name, size in sizes.most_common(4)]
    return shares + [("Other", 1 - sum(share for _, share in shares))]


def text_width(glyphs, value, size):
    return sum(glyphs[CMAP[ord(char)]].width for char in value) * size / UNITS


# GitHub shows README images without web fonts, so text is drawn as outlines.
def text(glyphs, value, size, x, y, fill, align_right=False):
    if align_right:
        x -= text_width(glyphs, value, size)
    scale = size / UNITS
    pen = SVGPathPen(glyphs, ntos=lambda n: f"{n:.1f}".rstrip("0").rstrip("."))
    for char in value:
        glyph = glyphs[CMAP[ord(char)]]
        glyph.draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
        x += glyph.width * scale
    return f'<path fill="{fill}" d="{pen.getCommands()}"/>'


def smooth(values, radius):
    for _ in range(2):
        windows = [values[max(0, i - radius) : i + radius + 1] for i in range(len(values))]
        values = [sum(window) / len(window) for window in windows]
    return values


def curve(points):
    path = f"M{points[0][0]:.1f} {points[0][1]:.1f}"
    for i in range(len(points) - 1):
        before, start, end = points[max(0, i - 1)], points[i], points[i + 1]
        after = points[min(len(points) - 1, i + 2)]
        path += (
            f"C{start[0] + (end[0] - before[0]) / 6:.1f} {start[1] + (end[1] - before[1]) / 6:.1f}"
            f" {end[0] - (after[0] - start[0]) / 6:.1f} {end[1] - (after[1] - start[1]) / 6:.1f}"
            f" {end[0]:.1f} {end[1]:.1f}"
        )
    return path


def ridge(values, base, height):
    peak = max(values)
    step = 720 / (len(values) - 1)
    return curve([(40 + i * step, base - height * value / peak) for i, value in enumerate(values)])


def ladybird(legs):
    return (
        f'<path d="M-9 0l-3-5M0 0v-5M9 0l3-5" stroke="{legs}" stroke-width="2.5" stroke-linecap="round"/>'
        f'<path d="M12-4a6 6 0 0 1 11-3v4H12z" fill="{legs}"/>'
        f'<path d="M20-9l5-5" stroke="{legs}" stroke-width="1.8" stroke-linecap="round"/>'
        '<path d="M-15-3a15 14 0 0 1 30 0z" fill="#e23b2e"/>'
        '<g fill="#1c1414"><circle cx="-6" cy="-8" r="2.4"/><circle cx="4" cy="-11" r="2.4"/>'
        '<circle cx="7" cy="-6" r="2.2"/></g>'
    )


def language_bar(shares, theme):
    parts = [
        f'<rect x="71" y="256" width="658" height="26" rx="13" fill="{theme["track"]}"'
        f' stroke="{theme["ink"]}" stroke-width="2.5"/><g clip-path="url(#bar)">'
    ]
    x = 76
    for (_, share), color in zip(shares, theme["languages"]):
        parts.append(f'<rect x="{x:.1f}" y="261" width="{share * 648 + 0.5:.1f}" height="16" fill="{color}"/>')
        x += share * 648
    parts.append("</g>")

    labels = [f"{name} {share:.0%}" for name, share in shares]
    dots = 22 * len(labels)
    size = min(20, 20 * (656 - dots - 60) / sum(text_width(BODY, label, 20) for label in labels))
    widths = [text_width(BODY, label, size) + 22 for label in labels]
    gap = (656 - sum(widths)) / (len(labels) - 1)
    x = 72
    for label, width, color in zip(labels, widths, theme["languages"]):
        parts.append(f'<circle cx="{x + 7:.1f}" cy="306" r="7" fill="{color}"/>')
        parts.append(text(BODY, label, size, x + 22, 313, theme["ink"]))
        x += width + gap
    return "".join(parts)


def draw(user, theme):
    calendar = user["contributionsCollection"]["contributionCalendar"]
    repos = user["repositories"]["nodes"]
    weeks = [sum(day["contributionCount"] for day in week["contributionDays"]) for week in calendar["weeks"]]
    front_values = smooth(weeks, 1)
    front = ridge(front_values, 440, 66)
    back = ridge(smooth(front_values, 4), 424, 53)
    today = datetime.now(timezone.utc)

    numbers = [
        (72, calendar["totalContributions"], "contributions in a year"),
        (336, user["pullRequests"]["totalCount"], "pull requests merged"),
        (600, sum(repo["stargazerCount"] for repo in repos), "stars"),
    ]
    stats = "".join(
        text(BOLD, f"{value:,}", 56, x, 206, theme["ink"]) + text(BODY, label, 21, x, 236, theme["muted"])
        for x, value, label in numbers
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="480" viewBox="0 0 800 480"><style>'
        f'.walk{{offset-path:path("{front}");offset-rotate:auto;offset-distance:62%;animation:walk 80s linear infinite}}'
        "@keyframes walk{0%{offset-distance:1%;opacity:0}2%{opacity:1}98%{opacity:1}100%{offset-distance:99%;opacity:0}}"
        "@media (prefers-reduced-motion:reduce){.walk{animation:none}}</style>"
        '<defs><clipPath id="card"><rect x="40" y="88" width="720" height="356" rx="18"/></clipPath>'
        '<clipPath id="bar"><rect x="76" y="261" width="648" height="16" rx="8"/></clipPath></defs>'
        f'<rect width="800" height="480" rx="18" fill="{theme["bg"]}"/>'
        f'<rect x="40" y="88" width="720" height="356" rx="18" fill="{theme["card"]}"/>'
        f'<path d="M40 144H760" stroke="{theme["track"]}" stroke-width="2"/>'
        + text(BOLD, "This one has 0 bugs. I checked.", 34, 40, 54, theme["ink"])
        + text(BODY, "GitHub stats", 24, 72, 126, theme["muted"])
        + text(BODY, f"Updated {today.day} {today:%b %Y}", 24, 728, 126, theme["muted"], align_right=True)
        + stats
        + language_bar(language_shares(repos), theme)
        + f'<g clip-path="url(#card)"><path d="{back}V460H40z" fill="{theme["hill_back"]}"/>'
        f'<path d="{front}V460H40z" fill="{theme["hill_front"]}"/>'
        f'<g class="walk">{ladybird(theme["legs"])}</g></g></svg>\n'
    )


user = fetch()
for name, theme in THEMES.items():
    (ROOT / "assets" / f"stats-{name}.svg").write_text(draw(user, theme), encoding="utf-8", newline="\n")

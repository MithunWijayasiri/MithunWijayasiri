"""Draws assets/stats-light.svg and assets/stats-dark.svg from live GitHub data."""

import json
import os
import random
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
        weeks { contributionDays { date weekday contributionLevel } }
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
        bg="#b9e6d3", ink="#12352c", muted="#33594e", track="#dcefe7", tile="#12352c", logo="#c9f5e2",
        levels=["#d6f1e5", "#93d3b8", "#55b08b", "#2b8562", "#125640"],
        languages=["#ff4f87", "#12352c", "#ffc93d", "#2f8f6b", "#b7c9c2"],
    ),
    "dark": dict(
        bg="#12382f", ink="#f1fbf6", muted="#a9d3c4", track="#2f6b5b", tile="#e4fbf1", logo="#12382f",
        levels=["#1b4b3f", "#2a6b56", "#3c9674", "#5cc498", "#a8f0cf"],
        languages=["#ff6f9c", "#f1fbf6", "#ffc93d", "#57b98f", "#7fa598"],
    ),
}
LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]

LEFT, WIDTH = 40, 720
GRID_TOP = 276
# Each path is drawn in a 24x24 box; a logo with two paths has its back shape first.
LOGOS = json.loads((ROOT / "scripts" / "logos.json").read_text(encoding="utf-8"))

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


def language_bar(shares, theme):
    parts = [
        f'<rect x="41" y="169" width="718" height="28" rx="14" fill="{theme["track"]}"'
        f' stroke="{theme["ink"]}" stroke-width="2.5"/><g clip-path="url(#bar)">'
    ]
    x = 46
    for (_, share), color in zip(shares, theme["languages"]):
        parts.append(f'<rect x="{x:.1f}" y="174" width="{share * 708 + 0.5:.1f}" height="18" fill="{color}"/>')
        x += share * 708
    parts.append("</g>")

    labels = [f"{name} {share:.0%}" for name, share in shares]
    dots = 24 * len(labels)
    size = min(22, 22 * (WIDTH - dots - 64) / sum(text_width(BODY, label, 22) for label in labels))
    widths = [text_width(BODY, label, size) + 24 for label in labels]
    gap = (WIDTH - sum(widths)) / (len(labels) - 1)
    x = LEFT
    for label, width, color in zip(labels, widths, theme["languages"]):
        parts.append(f'<circle cx="{x + 8:.1f}" cy="223" r="7.5" fill="{color}"/>')
        parts.append(text(BODY, label, size, x + 24, 230, theme["ink"]))
        x += width + gap
    return "".join(parts)


def place_tools(columns, today):
    """Picks a new 2x2 block of days for each tool every day, spread evenly across the year."""
    shuffle = random.Random(today.toordinal())
    names = list(LOGOS)
    shuffle.shuffle(names)
    zone = columns / len(names)
    places, row = [], -2
    for i, name in enumerate(names):
        column = int(i * zone + shuffle.uniform(0.15, 0.85) * (zone - 2))
        row = shuffle.choice([r for r in range(6) if abs(r - row) >= 2])
        places.append((name, column, row))
    return places


def activity_grid(weeks, theme, today):
    pitch = WIDTH / (len(weeks) - 0.16)
    cell = pitch * 0.84
    places = place_tools(len(weeks), today)
    covered = {(c + i, r + j) for _, c, r in places for i in (0, 1) for j in (0, 1)}

    parts = []
    month, label_x = weeks[0]["contributionDays"][0]["date"][:7], -99
    for column, week in enumerate(weeks):
        x = LEFT + column * pitch
        date = week["contributionDays"][0]["date"]
        if date[:7] != month:
            month = date[:7]
            if x - label_x > 34 and x < 735:
                parts.append(text(BODY, f"{datetime.fromisoformat(date):%b}", 16, x, GRID_TOP - 10, theme["muted"]))
                label_x = x
        for day in week["contributionDays"]:
            if (column, day["weekday"]) not in covered:
                parts.append(
                    f'<rect x="{x:.1f}" y="{GRID_TOP + day["weekday"] * pitch:.1f}" width="{cell:.1f}"'
                    f' height="{cell:.1f}" rx="2.4" fill="{theme["levels"][LEVELS.index(day["contributionLevel"])]}"/>'
                )

    side = pitch + cell
    for i, (name, column, row) in enumerate(places):
        x, y = LEFT + column * pitch + side / 2, GRID_TOP + row * pitch + side / 2
        *back, front = LOGOS[name]
        parts.append(
            f'<g transform="translate({x:.1f} {y:.1f})"><g class="pop" style="animation-delay:{i * 1.5}s">'
            f'<rect x="{-side / 2:.1f}" y="{-side / 2:.1f}" width="{side:.1f}" height="{side:.1f}" rx="5" fill="{theme["tile"]}"/>'
            f'<g transform="scale({side * 0.74 / 24:.3f}) translate(-12 -12)" fill="{theme["logo"]}">'
            + "".join(f'<path opacity=".6" d="{path}"/>' for path in back)
            + f'<path d="{front}"/></g></g></g>'
        )
    return "".join(parts)


def draw(user, theme):
    calendar = user["contributionsCollection"]["contributionCalendar"]
    repos = user["repositories"]["nodes"]
    today = datetime.now(timezone.utc)

    numbers = [
        (40, calendar["totalContributions"], "contributions in a year"),
        (330, user["pullRequests"]["totalCount"], "pull requests merged"),
        (620, sum(repo["stargazerCount"] for repo in repos), "stars"),
    ]
    stats = "".join(
        text(BOLD, f"{value:,}", 54, x, 124, theme["ink"]) + text(BODY, label, 20, x, 150, theme["muted"])
        for x, value, label in numbers
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="403" viewBox="0 0 800 403"><style>'
        ".pop{animation:pop 12s cubic-bezier(.37,0,.63,1) infinite}"
        "@keyframes pop{0%,8%,to{transform:none}4%{transform:scale(1.28) rotate(-6deg)}}"
        "@media (prefers-reduced-motion:reduce){.pop{animation:none}}</style>"
        '<defs><clipPath id="bar"><rect x="46" y="174" width="708" height="18" rx="9"/></clipPath></defs>'
        f'<rect width="800" height="403" rx="18" fill="{theme["bg"]}"/>'
        + text(BOLD, "This one has 0 bugs. I checked.", 34, 40, 54, theme["ink"])
        + text(BODY, f"Updated {today.day} {today:%b %Y}", 20, 760, 52, theme["muted"], align_right=True)
        + stats
        + language_bar(language_shares(repos), theme)
        + activity_grid(calendar["weeks"], theme, today)
        + "</svg>\n"
    )


user = fetch()
for name, theme in THEMES.items():
    (ROOT / "assets" / f"stats-{name}.svg").write_text(draw(user, theme), encoding="utf-8", newline="\n")

#!/usr/bin/env python3
"""Generate a self-hosted GitHub contribution calendar SVG."""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

API_URL = "https://api.github.com/graphql"
OUTPUT = Path("assets/activity-graph.svg")
USERNAME = os.getenv("GITHUB_USERNAME", "lokeshamarthaluri")

COLORS = {
    "background": "#1a1b27",
    "text": "#c0caf5",
    "muted": "#565f89",
    "border": "#292e42",
    "levels": {
        "NONE": "#292e42",
        "FIRST_QUARTILE": "#394b70",
        "SECOND_QUARTILE": "#3d59a1",
        "THIRD_QUARTILE": "#7aa2f7",
        "FOURTH_QUARTILE": "#bb9af7",
    },
}

QUERY = """
query($username: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $username) {
    contributionsCollection(from: $from, to: $to) {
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


def fetch_calendar(token: str, username: str, start: date, end: date) -> dict:
    payload = {
        "query": QUERY,
        "variables": {
            "username": username,
            "from": f"{start.isoformat()}T00:00:00Z",
            "to": f"{end.isoformat()}T23:59:59Z",
        },
    }
    request = Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "User-Agent": "github-profile-activity-graph",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API returned HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not reach GitHub GraphQL API: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("GitHub GraphQL API request timed out.") from exc

    if result.get("errors"):
        messages = "; ".join(item.get("message", "Unknown GraphQL error") for item in result["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")

    user = (result.get("data") or {}).get("user")
    if user is None:
        raise RuntimeError(f"GitHub user '{username}' was not found or is not accessible.")

    calendar = user.get("contributionsCollection", {}).get("contributionCalendar")
    if not calendar or "weeks" not in calendar:
        raise RuntimeError("GitHub returned no contribution calendar.")
    return calendar


def collect_days(calendar: dict) -> list[dict]:
    days = []
    seen = set()
    for week in calendar.get("weeks", []):
        for item in week.get("contributionDays", []):
            day = {
                "date": date.fromisoformat(item["date"]),
                "count": max(0, int(item.get("contributionCount", 0))),
                "level": item.get("contributionLevel", "NONE"),
            }
            if day["date"] not in seen:
                seen.add(day["date"])
                days.append(day)
    days.sort(key=lambda item: item["date"])
    return days


def make_svg(calendar: dict, days: list[dict], start: date, end: date) -> str:
    cell = 11
    gap = 4
    step = cell + gap
    left = 48
    top = 43
    weeks = calendar.get("weeks", [])
    week_count = max(1, len(weeks))
    width = max(760, left + week_count * step + 22)
    height = 190
    total = int(calendar.get("totalContributions", 0))
    level_colors = COLORS["levels"]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">GitHub contribution activity for ' + escape(USERNAME) + "</title>",
        '<desc id="desc">A daily contribution calendar from ' + start.isoformat() + " to " + end.isoformat() + f", showing {total} contributions.</desc>",
        f'<rect width="100%" height="100%" rx="12" fill="{COLORS["background"]}"/>',
        f'<text x="{left}" y="23" fill="{COLORS["text"]}" font-family="Segoe UI,Arial,sans-serif" font-size="14" font-weight="600">{total} contributions in the selected year</text>',
    ]

    for label, row in [("Mon", 1), ("Wed", 3), ("Fri", 5)]:
        y = top + row * step + 9
        parts.append(f'<text x="5" y="{y}" fill="{COLORS["muted"]}" font-family="Segoe UI,Arial,sans-serif" font-size="10">{label}</text>')

    month_seen = set()
    for week_index, week in enumerate(weeks):
        week_days = week.get("contributionDays", [])
        if not week_days:
            continue
        first_day = date.fromisoformat(week_days[0]["date"])
        month_key = (first_day.year, first_day.month)
        if month_key not in month_seen:
            month_seen.add(month_key)
            x = left + week_index * step
            parts.append(f'<text x="{x}" y="38" fill="{COLORS["muted"]}" font-family="Segoe UI,Arial,sans-serif" font-size="10">{first_day.strftime("%b")}</text>')

        for item in week_days:
            current = date.fromisoformat(item["date"])
            row = (current.weekday() + 1) % 7
            x = left + week_index * step
            y = top + row * step
            count = int(item.get("contributionCount", 0))
            level = item.get("contributionLevel", "NONE")
            fill = level_colors.get(level, level_colors["NONE"])
            tooltip = f'{count} contributions on {current.isoformat()}'
            parts.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{fill}">'
                f'<title>{escape(tooltip)}</title></rect>'
            )

    legend_y = height - 17
    legend_x = width - 175
    parts.append(f'<text x="{legend_x - 34}" y="{legend_y + 9}" fill="{COLORS["muted"]}" font-family="Segoe UI,Arial,sans-serif" font-size="10">Less</text>')
    for index, color in enumerate(level_colors.values()):
        x = legend_x + index * 16
        parts.append(f'<rect x="{x}" y="{legend_y}" width="11" height="11" rx="2" fill="{color}"/>')
    parts.append(f'<text x="{legend_x + 86}" y="{legend_y + 9}" fill="{COLORS["muted"]}" font-family="Segoe UI,Arial,sans-serif" font-size="10">More</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def main() -> int:
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        print("ERROR: GITHUB_TOKEN is missing.", file=sys.stderr)
        return 1
    if not USERNAME:
        print("ERROR: GITHUB_USERNAME is missing.", file=sys.stderr)
        return 1

    end = date.today()
    start = end - timedelta(days=364)
    try:
        calendar = fetch_calendar(token, USERNAME, start, end)
        days = collect_days(calendar)
        if not days:
            raise RuntimeError("The contribution calendar contained no daily records.")
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(make_svg(calendar, days, start, end), encoding="utf-8")
        print(f"Generated {OUTPUT} for {USERNAME}: {calendar.get('totalContributions', 0)} contributions.")
        return 0
    except (RuntimeError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

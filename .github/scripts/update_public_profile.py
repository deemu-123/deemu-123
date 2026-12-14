#!/usr/bin/env python3
"""Sync public repository metadata and a public-only activity visual."""

from __future__ import annotations

import argparse
import json
import math
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USERNAME = "deemu-123"
PROFILE_REPOSITORY = USERNAME.casefold()
REPOSITORIES_API = f"https://api.github.com/users/{USERNAME}/repos?type=owner&sort=updated&per_page=100"
SEARCH_API = "https://api.github.com/search/commits"
START_MARKER = "<!-- PUBLIC_REPOSITORIES_START -->"
END_MARKER = "<!-- PUBLIC_REPOSITORIES_END -->"
ACTIVITY_SVG = Path("profile-3d-contrib/profile-night-rainbow.svg")
ACTIVITY_DAYS = 35


def fetch_json(url: str) -> object:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "deemu-123-public-profile-sync",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"GitHub public API request failed: {error}") from error


def fetch_repository_page(page: int) -> list[dict[str, object]]:
    data = fetch_json(f"{REPOSITORIES_API}&page={page}")
    if not isinstance(data, list):
        raise RuntimeError("GitHub returned an unexpected repository-list response")
    return data


def is_public_owned_repository(repository: dict[str, object]) -> bool:
    owner = repository.get("owner")
    name = repository.get("name")
    if not isinstance(owner, dict) or not isinstance(name, str):
        return False
    owner_login = owner.get("login")
    if not isinstance(owner_login, str):
        return False
    return (
        repository.get("private") is False
        and owner_login.casefold() == USERNAME.casefold()
        and name.casefold() != PROFILE_REPOSITORY
    )


def list_public_repositories() -> list[dict[str, object]]:
    repositories: list[dict[str, object]] = []
    page = 1
    while True:
        results = fetch_repository_page(page)
        repositories.extend(
            repository
            for repository in results
            if isinstance(repository, dict) and is_public_owned_repository(repository)
        )
        if len(results) < 100:
            break
        page += 1
    return sorted(
        repositories,
        key=lambda repository: (
            str(repository.get("pushed_at") or ""),
            str(repository.get("name") or "").casefold(),
        ),
        reverse=True,
    )


def search_public_commits(start: date, end: date) -> Counter[date]:
    # Deliberately unauthenticated: GitHub's search then returns public commits only.
    query = (
        f"author:{USERNAME} author-date:>={start.isoformat()} "
        f"author-date:<={end.isoformat()} -repo:{USERNAME}/{PROFILE_REPOSITORY}"
    )
    counts: Counter[date] = Counter()
    first_page = fetch_json(
        f"{SEARCH_API}?{urlencode({'q': query, 'sort': 'author-date', 'order': 'desc', 'per_page': 100, 'page': 1})}"
    )
    if not isinstance(first_page, dict) or not isinstance(first_page.get("items"), list):
        raise RuntimeError("GitHub returned an unexpected public commit-search response")
    if first_page.get("incomplete_results") is True:
        raise RuntimeError("GitHub returned incomplete public commit-search results")
    total = first_page.get("total_count")
    if not isinstance(total, int) or total > 1000:
        raise RuntimeError("Public commit-search results exceed GitHub's reliable pagination limit")

    page_count = (total + 99) // 100
    pages = [first_page]
    for page in range(2, page_count + 1):
        time.sleep(6)
        data = fetch_json(
            f"{SEARCH_API}?{urlencode({'q': query, 'sort': 'author-date', 'order': 'desc', 'per_page': 100, 'page': page})}"
        )
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise RuntimeError("GitHub returned an unexpected public commit-search page")
        if data.get("incomplete_results") is True:
            raise RuntimeError("GitHub returned incomplete public commit-search results")
        pages.append(data)

    for page in pages:
        for item in page["items"]:
            if not isinstance(item, dict):
                continue
            repository = item.get("repository")
            commit = item.get("commit")
            if not isinstance(repository, dict) or not isinstance(commit, dict):
                continue
            full_name = repository.get("full_name")
            if not isinstance(full_name, str) or full_name.casefold() == f"{USERNAME}/{PROFILE_REPOSITORY}".casefold():
                continue
            author = commit.get("author")
            if not isinstance(author, dict) or not isinstance(author.get("date"), str):
                continue
            try:
                committed_on = datetime.fromisoformat(author["date"].replace("Z", "+00:00")).date()
            except ValueError as error:
                raise RuntimeError("GitHub returned an invalid public commit timestamp") from error
            if start <= committed_on <= end:
                counts[committed_on] += 1
    return counts


def display_date(value: object) -> str:
    if not isinstance(value, str) or not value:
        return "No pushes yet"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError as error:
        raise RuntimeError(f"GitHub returned an invalid push timestamp: {value}") from error


def render_repository_table(repositories: list[dict[str, object]]) -> str:
    if not repositories:
        return "_No public repositories found._"

    lines = [
        "| Public repository | Primary language | Latest push (UTC) |",
        "| :-- | :-- | :-- |",
    ]
    for repository in repositories:
        name = repository.get("name")
        url = repository.get("html_url")
        language = repository.get("language") or "—"
        if not isinstance(name, str) or not isinstance(url, str):
            raise RuntimeError("GitHub returned a repository without a name or URL")
        if not url.startswith(f"https://github.com/{USERNAME}/"):
            raise RuntimeError("GitHub returned an unexpected repository URL")
        language_text = str(language).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| [{name}]({url}) | {language_text} | {display_date(repository.get('pushed_at'))} |"
        )
    return "\n".join(lines)


def render_activity_svg(counts: Counter[date], today: date) -> str:
    start = today - timedelta(days=ACTIVITY_DAYS - 1)
    days = [start + timedelta(days=offset) for offset in range(ACTIVITY_DAYS)]
    peak = max((counts.get(day, 0) for day in days), default=0)
    total = sum(counts.get(day, 0) for day in days)
    active_days = sum(counts.get(day, 0) > 0 for day in days)
    palette = {
        0: ("#202944", "#293653", "#172039"),
        1: ("#176b8d", "#39a6c1", "#104665"),
        2: ("#008f9b", "#34dfd0", "#08616f"),
        3: ("#6655c8", "#a493ff", "#3d327e"),
        4: ("#d04291", "#ff91c9", "#8e2867"),
    }
    bars: list[str] = []
    for index, day in enumerate(days):
        count = counts.get(day, 0)
        week, weekday = divmod(index, 7)
        x = 138 + week * 132 + weekday * 44
        base_y = 268 - week * 18 + weekday * 7
        height = 5 if count == 0 or peak == 0 else 8 + int(48 * math.sqrt(count / peak))
        level = 0 if count == 0 else min(4, 1 + (count - 1) * 4 // max(peak, 1))
        front, top, side = palette[level]
        width, depth = 29, 10
        top_y = base_y - height
        bars.append(
            f'<g><title>{day.isoformat()}: {count} public commits</title>'
            f'<polygon points="{x},{top_y} {x + width},{top_y} {x + width + depth},{top_y - 6} {x + depth},{top_y - 6}" fill="{top}" stroke="#d7faff" stroke-opacity=".24"/>'
            f'<polygon points="{x},{top_y} {x + width},{top_y} {x + width},{base_y} {x},{base_y}" fill="{front}" stroke="#d7faff" stroke-opacity=".18"/>'
            f'<polygon points="{x + width},{top_y} {x + width + depth},{top_y - 6} {x + width + depth},{base_y - 6} {x + width},{base_y}" fill="{side}" stroke="#d7faff" stroke-opacity=".18"/></g>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 360" role="img" aria-labelledby="title desc">
  <title id="title">Public commits over the last {ACTIVITY_DAYS} days</title>
  <desc id="desc">An isometric bar chart showing {total} public commits across {active_days} active days, through {today.isoformat()} UTC.</desc>
  <defs>
    <linearGradient id="background" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#081426"/><stop offset=".58" stop-color="#191637"/><stop offset="1" stop-color="#30153e"/></linearGradient>
    <radialGradient id="aura"><stop offset="0" stop-color="#35e5d3" stop-opacity=".2"/><stop offset="1" stop-color="#35e5d3" stop-opacity="0"/></radialGradient>
    <filter id="glow" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="7" result="blur"/><feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
    <style>
      .pulse {{ animation: pulse 4.5s ease-in-out infinite; }}
      @keyframes pulse {{ 0%,100% {{ opacity: .45; }} 50% {{ opacity: .9; }} }}
      @media (prefers-reduced-motion: reduce) {{ .pulse {{ animation: none; }} }}
    </style>
  </defs>
  <rect width="1100" height="360" rx="22" fill="url(#background)"/>
  <ellipse cx="755" cy="190" rx="410" ry="235" fill="url(#aura)" class="pulse"/>
  <path d="M112 275 875 275 1016 213 254 213Z" fill="#10182f" stroke="#6774a3" stroke-opacity=".42"/>
  <g stroke="#6b79a5" stroke-opacity=".22" fill="none"><path d="m112 275 142-62m150 62 142-62m150 62 142-62m150 62 142-62"/><path d="m245 250 763 0m-802 18 763 0m-726-36 763 0"/></g>
  <text x="54" y="57" fill="#71f0e3" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="14" font-weight="700" letter-spacing="4">PUBLIC ACTIVITY · LAST {ACTIVITY_DAYS} DAYS</text>
  <text x="54" y="99" fill="#f4f3ff" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="28" font-weight="800">A little progress, every day.</text>
  <text x="54" y="127" fill="#acb9d6" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="14">Public commits only · as of {today.isoformat()} UTC</text>
  <text x="1045" y="70" text-anchor="end" fill="#ff8ecb" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="35" font-weight="800" filter="url(#glow)">{total}</text>
  <text x="1045" y="93" text-anchor="end" fill="#c6cce3" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12" letter-spacing="2">PUBLIC COMMITS</text>
  <g>{''.join(bars)}</g>
  <text x="125" y="333" fill="#acb9d6" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12" letter-spacing="1">35 DAYS AGO</text>
  <text x="950" y="333" text-anchor="end" fill="#acb9d6" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12" letter-spacing="1">TODAY</text>
  <g transform="translate(770 315)" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" fill="#c6cce3">
    <rect x="0" y="-10" width="13" height="13" rx="3" fill="#202944"/><text x="18" y="1">0</text>
    <rect x="48" y="-10" width="13" height="13" rx="3" fill="#176b8d"/><text x="66" y="1">1</text>
    <rect x="96" y="-10" width="13" height="13" rx="3" fill="#008f9b"/><text x="114" y="1">2–3</text>
    <rect x="158" y="-10" width="13" height="13" rx="3" fill="#d04291"/><text x="176" y="1">4+</text>
  </g>
  <rect x="1" y="1" width="1098" height="358" rx="21" fill="none" stroke="#9185e8" stroke-opacity=".52"/>
</svg>'''


def update_readme(readme_path: Path, repositories: list[dict[str, object]]) -> bool:
    content = readme_path.read_text(encoding="utf-8")
    if content.count(START_MARKER) != 1 or content.count(END_MARKER) != 1:
        raise RuntimeError("README must contain exactly one public-repositories marker pair")

    start = content.index(START_MARKER) + len(START_MARKER)
    end = content.index(END_MARKER)
    if start >= end:
        raise RuntimeError("README public-repositories markers are out of order")

    updated = content[:start] + "\n" + render_repository_table(repositories) + "\n" + content[end:]
    if updated == content:
        return False
    readme_path.write_text(updated, encoding="utf-8")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readme", type=Path, default=Path("README.md"))
    args = parser.parse_args()

    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=ACTIVITY_DAYS - 1)
    repositories = list_public_repositories()
    commit_counts = search_public_commits(start, today)
    readme_changed = update_readme(args.readme, repositories)
    ACTIVITY_SVG.parent.mkdir(parents=True, exist_ok=True)
    svg = render_activity_svg(commit_counts, today)
    svg_changed = not ACTIVITY_SVG.exists() or ACTIVITY_SVG.read_text(encoding="utf-8") != svg
    if svg_changed:
        ACTIVITY_SVG.write_text(svg, encoding="utf-8")
    print(
        f"Public profile sync complete: {len(repositories)} public repositories, "
        f"{sum(commit_counts.values())} public commits in the last {ACTIVITY_DAYS} days. "
        f"README changed: {readme_changed}; visual changed: {svg_changed}."
    )


if __name__ == "__main__":
    main()

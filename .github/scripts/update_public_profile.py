#!/usr/bin/env python3
"""Refresh the profile README using only repositories visible to the public."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USERNAME = "deemu-123"
PROFILE_REPOSITORY = USERNAME.casefold()
API_URL = f"https://api.github.com/users/{USERNAME}/repos?type=owner&sort=updated&per_page=100"
START_MARKER = "<!-- PUBLIC_REPOSITORIES_START -->"
END_MARKER = "<!-- PUBLIC_REPOSITORIES_END -->"


def fetch_page(page: int) -> list[dict[str, object]]:
    request = Request(
        f"{API_URL}&page={page}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "deemu-123-public-profile-sync",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not fetch public repositories: {error}") from error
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
        results = fetch_page(page)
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

    repositories = list_public_repositories()
    if update_readme(args.readme, repositories):
        print(f"Updated README with {len(repositories)} public repositories.")
    else:
        print("Public repository index is already current.")


if __name__ == "__main__":
    main()

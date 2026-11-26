"""Refresh the open source contributions section of the profile README.

Reads pull requests authored by the profile owner in repositories owned by
someone else, groups them by repository and rewrites the block between the
markers in README.md. Uses only the standard library and the GitHub REST API.

Environment:
    GITHUB_TOKEN  token for the API (the workflow's default token is enough)
    GH_USER       GitHub login, defaults to Eliot5566
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

USER = os.environ.get("GH_USER", "Eliot5566")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = Path(__file__).resolve().parent.parent / "README.md"
START = "<!-- OSS-CONTRIBUTIONS:START -->"
END = "<!-- OSS-CONTRIBUTIONS:END -->"

# Shown first, in this order, once they have at least one merged PR.
FEATURED = [
    "NVIDIA/cudaq-pulse",
    "open-telemetry/opentelemetry-kotlin",
    "open-telemetry/opentelemetry-java",
    "pydata/sparse",
    "SQLMesh/sqlmesh",
    "jupytext/jupytext",
    "tortoise/tortoise-orm",
    "strictdoc-project/strictdoc",
]
# Curated link lists are counted in the totals but not listed by name.
HIDDEN_NAME_PATTERN = re.compile(r"(^|/)awesome-", re.IGNORECASE)
MAX_FEATURED = 8


def api(path: str, params: dict | None = None) -> dict:
    url = "https://api.github.com" + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            # The search API allows 30 requests a minute; back off on limits.
            limited = err.code == 429 or (
                err.code == 403 and err.headers.get("X-RateLimit-Remaining") == "0"
            )
            if limited and attempt < 2:
                time.sleep(30)
                continue
            raise
    raise RuntimeError("unreachable")


def search_prs(state_query: str) -> list[dict]:
    query = f"author:{USER} is:pr {state_query} -user:{USER}"
    items: list[dict] = []
    page = 1
    while True:
        data = api("/search/issues", {"q": query, "per_page": 100, "page": page})
        items.extend(data["items"])
        if len(items) >= data["total_count"] or not data["items"] or page >= 10:
            return items
        page += 1


def repo_name(item: dict) -> str:
    return item["repository_url"].split("/repos/", 1)[1]


def merged_at(item: dict) -> str:
    return (item.get("pull_request") or {}).get("merged_at") or item.get("closed_at") or ""


def build_section() -> str:
    merged = search_prs("is:merged")
    open_prs = search_prs("is:open")

    by_repo: dict[str, list[dict]] = defaultdict(list)
    for item in merged:
        by_repo[repo_name(item)].append(item)
    for prs in by_repo.values():
        prs.sort(key=merged_at, reverse=True)

    visible = [r for r in by_repo if not HIDDEN_NAME_PATTERN.search(r)]
    stars: dict[str, int] = {}
    for repo in visible:
        try:
            stars[repo] = api(f"/repos/{repo}").get("stargazers_count", 0)
        except urllib.error.HTTPError:
            stars[repo] = 0

    featured = [r for r in FEATURED if r in by_repo][:MAX_FEATURED]
    others = sorted(
        (r for r in visible if r not in featured),
        key=lambda r: (-stars.get(r, 0), r.lower()),
    )

    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    lines = [
        START,
        "### Open source contributions",
        "",
        f"**{len(merged)} merged pull requests** in **{len(by_repo)} external projects**, "
        f"with {len(open_prs)} more in review. Updated {today}.",
        "",
    ]
    if featured:
        lines += [
            "| | Project | Merged | Stars | Latest merged PR |",
            "|---|---|---:|---:|---|",
        ]
        for repo in featured:
            owner = repo.split("/", 1)[0]
            latest = by_repo[repo][0]
            title = latest["title"].replace("|", "\\|")
            lines.append(
                f'| <img src="https://github.com/{owner}.png?size=40" width="20" height="20" alt="{owner}"> '
                f"| [{repo}](https://github.com/{repo}) "
                f"| {len(by_repo[repo])} | {stars.get(repo, 0):,} "
                f"| [#{latest['number']}]({latest['html_url']}) {title} |"
            )
        lines.append("")
    if others:
        listed = ", ".join(
            f"[{r}](https://github.com/{r}/pulls?q=is%3Apr+author%3A{USER}+is%3Amerged)"
            + (f" ({len(by_repo[r])})" if len(by_repo[r]) > 1 else "")
            for r in others
        )
        lines += [f"Also merged in: {listed}.", ""]
    lines += [
        f"[All merged PRs](https://github.com/search?q=author%3A{USER}+is%3Apr+is%3Amerged+-user%3A{USER}&type=pullrequests)"
        f" · [Open PRs](https://github.com/search?q=author%3A{USER}+is%3Apr+is%3Aopen+-user%3A{USER}&type=pullrequests)",
        END,
    ]
    return "\n".join(lines)


def main() -> int:
    text = README.read_text(encoding="utf-8")
    section = build_section()
    if START in text and END in text:
        before, rest = text.split(START, 1)
        after = rest.split(END, 1)[1]
        new_text = before + section + after
    else:
        new_text = text.rstrip("\n") + "\n\n" + section + "\n"
    if new_text != text:
        README.write_text(new_text, encoding="utf-8")
        print("README updated")
    else:
        print("README unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())

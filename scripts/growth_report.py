#!/usr/bin/env python3
"""Print a monthly growth report for StreamRecorder.

Combines GitHub repository metrics (stars, forks, issues) with release asset downloads
grouped by operating system. GoatCounter visitors, sources and events are reviewed in its
dashboard; this script only prints the reminder because the API token is kept private.

Usage:
    python scripts/growth_report.py
    GITHUB_TOKEN=... python scripts/growth_report.py --days 30
    python scripts/growth_report.py --json > report.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

DEFAULT_REPO = "StreamRecorderApp/StreamRecorder"
PLATFORMS = ("Windows", "macOS", "Linux", "Other")
GOATCOUNTER_URL = "https://streamrecorder.goatcounter.com/"


def classify_asset(name: str) -> str | None:
    """Return the OS for a release asset, or None for signatures and manifests."""
    lower = name.lower()
    if lower.endswith((".sig", ".asc", ".json", ".txt", ".sha256", ".blockmap")):
        return None
    if lower.startswith("sha256"):
        return None
    if lower.endswith((".exe", ".msi")):
        return "Windows"
    if "macos" in lower or lower.endswith((".dmg", ".pkg", ".app.tar.gz")):
        return "macOS"
    if lower.endswith((".deb", ".rpm", ".appimage")) or ".pkg.tar.zst" in lower:
        return "Linux"
    return "Other"


def summarize_releases(releases: list[dict]) -> dict:
    """Aggregate release asset download counts per OS and per release."""
    by_platform = {platform: 0 for platform in PLATFORMS}
    rows = []
    for release in releases:
        if release.get("draft"):
            continue
        counts = {platform: 0 for platform in PLATFORMS}
        for asset in release.get("assets") or []:
            platform = classify_asset(str(asset.get("name") or ""))
            if platform is None:
                continue
            count = int(asset.get("download_count") or 0)
            counts[platform] += count
        total = sum(counts.values())
        for platform in PLATFORMS:
            by_platform[platform] += counts[platform]
        rows.append(
            {
                "tag": release.get("tag_name") or "?",
                "published_at": release.get("published_at") or "",
                "prerelease": bool(release.get("prerelease")),
                **counts,
                "total": total,
            }
        )
    rows.sort(key=lambda row: row["published_at"], reverse=True)
    return {
        "total": sum(by_platform.values()),
        "by_platform": by_platform,
        "releases": rows,
    }


def format_report(data: dict) -> str:
    """Format the report as Markdown-friendly plain text."""
    downloads = data["downloads"]
    lines = [
        f"# Growth report - {data['repo']}",
        f"Generated: {data['generated_at']} (last {data['days']} days)",
        "",
        "## Repository",
        f"- Stars: {data['stars']}",
        f"- Forks: {data['forks']}",
        f"- Watchers (subscribers): {data['subscribers']}",
        f"- Open issues: {data['open_issues']}",
        f"- Issues opened in last {data['days']} days: {data['issues_opened']}",
        f"- Issues closed in last {data['days']} days: {data['issues_closed']}",
        "",
        "## Release downloads (all published releases)",
    ]
    for platform in PLATFORMS:
        lines.append(f"- {platform}: {downloads['by_platform'][platform]}")
    lines.append(f"- Total: {downloads['total']}")
    lines += [
        "",
        "| Release | Published | Windows | macOS | Linux | Other | Total |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in downloads["releases"]:
        date = (row["published_at"] or "")[:10]
        tag = f"{row['tag']} (pre)" if row["prerelease"] else row["tag"]
        lines.append(
            f"| {tag} | {date} | {row['Windows']} | {row['macOS']} | "
            f"{row['Linux']} | {row['Other']} | {row['total']} |"
        )
    if not downloads["releases"]:
        lines.append("| _no releases_ | | | | | | |")
    lines += [
        "",
        "## GoatCounter (manual)",
        f"- Dashboard: {GOATCOUNTER_URL}",
        "- Review unique visitors, top referrers/sources and the events:",
        "  - `campaign/visit/<source>` for UTM-tagged visits;",
        "  - `download/latest/<source>` for download button clicks.",
        "- UTM link format and the monthly routine: `marketing/tracking.md`.",
    ]
    return "\n".join(lines) + "\n"


def _request_json(url: str, token: str | None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "StreamRecorderApp-growth-report",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = error.read().decode("utf-8", "replace")[:300]
        except OSError:
            pass
        hint = f" ({detail})" if detail else ""
        raise RuntimeError(f"GitHub API returned HTTP {error.code} for {url}{hint}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach GitHub API: {error.reason}") from error


def _api_get(path: str, token: str | None, params: dict | None = None) -> dict:
    url = f"https://api.github.com{path}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    return _request_json(url, token)


def _search_count(repo: str, query: str, token: str | None) -> int | None:
    try:
        data = _api_get(
            "/search/issues",
            token,
            {"q": f"repo:{repo} is:issue {query}", "per_page": 1},
        )
        return int(data.get("total_count", 0))
    except RuntimeError:
        return None


def collect_report(repo: str, token: str | None, days: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    repository = _api_get(f"/repos/{repo}", token)
    releases = _api_get(f"/repos/{repo}/releases", token, {"per_page": 100})
    if not isinstance(releases, list):
        releases = []
    open_issues = _search_count(repo, "is:open", token)
    if open_issues is None:
        open_issues = int(repository.get("open_issues_count") or 0)
    return {
        "repo": repo,
        "generated_at": now.strftime("%Y-%m-%d"),
        "days": days,
        "stars": int(repository.get("stargazers_count") or 0),
        "forks": int(repository.get("forks_count") or 0),
        "subscribers": int(repository.get("subscribers_count") or 0),
        "open_issues": open_issues,
        "issues_opened": _search_count(repo, f"created:>={since}", token),
        "issues_closed": _search_count(repo, f"closed:>={since}", token),
        "downloads": summarize_releases(releases),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Monthly growth report for StreamRecorder.")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub repository (default: {DEFAULT_REPO})")
    parser.add_argument("--days", type=int, default=30, help="Window for issue metrics (default: 30)")
    parser.add_argument("--token", default=None, help="GitHub token (default: GITHUB_TOKEN or GH_TOKEN)")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of the text report")
    args = parser.parse_args(argv)
    if args.days < 1:
        parser.error("--days must be at least 1")
    token = args.token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    try:
        data = collect_report(args.repo, token, args.days)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(format_report(data), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

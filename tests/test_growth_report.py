from scripts.growth_report import (
    classify_asset,
    format_report,
    summarize_releases,
)


def test_classify_asset_groups_platforms_and_ignores_metadata():
    assert classify_asset("StreamRecorder_0.14.6_x64-setup.exe") == "Windows"
    assert classify_asset("StreamRecorder-0.14.6-macos-arm64.zip") == "macOS"
    assert classify_asset("StreamRecorder_0.14.6_amd64.deb") == "Linux"
    assert classify_asset("StreamRecorder-0.14.6-1.x86_64.rpm") == "Linux"
    assert classify_asset("StreamRecorder_0.14.6_amd64.AppImage") == "Linux"
    assert classify_asset("streamrecorder-bin-0.14.6-1-x86_64.pkg.tar.zst") == "Linux"
    assert classify_asset("StreamRecorder-0.14.6.dmg") == "macOS"
    assert classify_asset("StreamRecorder_aarch64.app.tar.gz") == "macOS"
    assert classify_asset("StreamRecorder-0.14.6.zip") == "Other"
    for ignored in (
        "StreamRecorder_0.14.6_x64-setup.exe.sig",
        "StreamRecorder_0.14.6_amd64.deb.sig",
        "latest.json",
        "SHA256SUMS",
        "release.blockmap",
    ):
        assert classify_asset(ignored) is None


def test_summarize_releases_counts_only_published_real_assets():
    releases = [
        {
            "tag_name": "0.14.5",
            "published_at": "2026-12-27T10:00:00Z",
            "draft": False,
            "prerelease": False,
            "assets": [
                {"name": "StreamRecorder_0.14.5_x64-setup.exe", "download_count": 10},
                {"name": "StreamRecorder_0.14.5_x64-setup.exe.sig", "download_count": 99},
                {"name": "StreamRecorder_0.14.5_amd64.deb", "download_count": 4},
                {"name": "latest.json", "download_count": 7},
            ],
        },
        {
            "tag_name": "0.14.6",
            "published_at": "2026-12-28T10:00:00Z",
            "draft": False,
            "prerelease": True,
            "assets": [
                {"name": "StreamRecorder_0.14.6_x64-setup.exe", "download_count": 3},
                {"name": "StreamRecorder-0.14.6-macos-arm64.zip", "download_count": 2},
            ],
        },
        {
            "tag_name": "0.15.0-draft",
            "published_at": "2026-12-29T10:00:00Z",
            "draft": True,
            "assets": [{"name": "StreamRecorder_0.15.0_x64-setup.exe", "download_count": 50}],
        },
    ]

    summary = summarize_releases(releases)

    assert summary["total"] == 19
    assert summary["by_platform"] == {
        "Windows": 13,
        "macOS": 2,
        "Linux": 4,
        "Other": 0,
    }
    assert [row["tag"] for row in summary["releases"]] == ["0.14.6", "0.14.5"]
    assert summary["releases"][0]["total"] == 5
    assert summary["releases"][0]["prerelease"] is True
    assert summary["releases"][1]["total"] == 14


def test_format_report_renders_sections_and_reminders():
    summary = summarize_releases(
        [
            {
                "tag_name": "0.14.6",
                "published_at": "2026-12-27T10:00:00Z",
                "draft": False,
                "prerelease": False,
                "assets": [{"name": "StreamRecorder_0.14.6_x64-setup.exe", "download_count": 8}],
            }
        ]
    )
    text = format_report(
        {
            "repo": "StreamRecorderApp/StreamRecorder",
            "generated_at": "2026-12-27",
            "days": 30,
            "stars": 12,
            "forks": 1,
            "subscribers": 12,
            "open_issues": 2,
            "issues_opened": 3,
            "issues_closed": 1,
            "downloads": summary,
        }
    )

    assert "# Growth report - StreamRecorderApp/StreamRecorder" in text
    assert "- Stars: 12" in text
    assert "- Issues opened in last 30 days: 3" in text
    assert "- Windows: 8" in text
    assert "| 0.14.6 | 2026-12-27 | 8 | 0 | 0 | 0 | 8 |" in text
    assert "campaign/visit/<source>" in text
    assert "download/latest/<source>" in text
    assert "marketing/tracking.md" in text

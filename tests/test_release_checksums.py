import scripts.release_checksums as release_checksums
from scripts.release_checksums import checksum_lines, is_checksum_asset


def test_checksum_assets_exclude_signatures_and_updater_metadata():
    names = [
        "StreamRecorder_0.14.7_x64-setup.exe",
        "StreamRecorder_0.14.7_x64-setup.exe.sig",
        "StreamRecorder_0.14.7_amd64.deb",
        "StreamRecorder-0.14.7-macos-arm64.zip",
        "StreamRecorder_aarch64.app.tar.gz",
        "StreamRecorder_aarch64.app.tar.gz.sig",
        "latest.json",
        "SHA256SUMS",
        "SHA256SUMS.asc",
        "streamrecorder-bin-0.14.7-1-x86_64.pkg.tar.zst",
    ]
    assert [name for name in names if is_checksum_asset(name)] == [
        "StreamRecorder_0.14.7_x64-setup.exe",
        "StreamRecorder_0.14.7_amd64.deb",
        "StreamRecorder-0.14.7-macos-arm64.zip",
        "StreamRecorder_aarch64.app.tar.gz",
        "streamrecorder-bin-0.14.7-1-x86_64.pkg.tar.zst",
    ]


def test_checksum_lines_use_api_digests_sorted_by_name():
    release = {
        "assets": [
            {"name": "StreamRecorder_0.14.7_x64-setup.exe", "digest": "sha256:" + "b" * 64},
            {"name": "StreamRecorder_0.14.7_x64-setup.exe.sig", "digest": "sha256:" + "f" * 64},
            {"name": "latest.json", "digest": "sha256:" + "e" * 64},
            {"name": "StreamRecorder-0.14.7-macos-arm64.zip", "digest": "sha256:" + "a" * 64},
            {"name": "SHA256SUMS", "digest": "sha256:" + "d" * 64},
        ]
    }
    lines = checksum_lines(release, token="unused")
    assert lines == [
        f"{'a' * 64}  StreamRecorder-0.14.7-macos-arm64.zip",
        f"{'b' * 64}  StreamRecorder_0.14.7_x64-setup.exe",
    ]


def test_get_release_falls_back_to_the_release_list_for_drafts(monkeypatch):
    calls = []

    def fake_request(url, token, method="GET", data=None, headers=None):
        calls.append(url)
        if "/releases/tags/" in url:
            raise RuntimeError("GitHub API HTTP 404 for GET tags")
        return b'[{"id": 9, "tag_name": "1.2.3-beta.1", "draft": true, "assets": []}]'

    monkeypatch.setattr(release_checksums, "_request", fake_request)
    release = release_checksums._get_release("owner/repo", "1.2.3-beta.1", "token")
    assert release["id"] == 9
    assert any("/releases?per_page=100&page=1" in url for url in calls)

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

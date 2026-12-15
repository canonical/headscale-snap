"""Unit tests for the snap's post-refresh hook, which blocks skipping a minor version."""

import os
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "snap" / "hooks" / "post-refresh"


def run_hook(tmp_path, new_version, recorded=None, other_versions=()):
    """Run the hook as revision "new" of a snap whose other mounted revisions are given.

    `recorded` is the content of the version file the previous revision left in
    $SNAP_DATA; None means it predates the hook and left none.
    """
    snap_root = tmp_path / "snap" / "headscale"
    revisions = {f"x{i}": version for i, version in enumerate(other_versions, 1)}
    revisions["new"] = new_version
    for revision, version in revisions.items():
        meta = snap_root / revision / "meta"
        meta.mkdir(parents=True)
        (meta / "snap.yaml").write_text(f"name: headscale\nversion: '{version}'\n")
    (snap_root / "current").symlink_to("new")

    snap_data = tmp_path / "data"
    snap_data.mkdir()
    if recorded is not None:
        (snap_data / "version").write_text(f"{recorded}\n")

    env = dict(
        os.environ,
        SNAP=str(snap_root / "new"),
        SNAP_DATA=str(snap_data),
        SNAP_REVISION="new",
        SNAP_VERSION=new_version,
    )
    result = subprocess.run(["sh", str(HOOK)], env=env, capture_output=True, text=True)
    return result, snap_data / "version"


@pytest.mark.parametrize(
    "recorded, new_version",
    [
        ("0.29.5", "0.29.8"),  # patch release on the same track
        ("0.28.0", "0.29.8"),  # next minor version
        ("0.29.8", "0.28.0"),  # downgrade, left to upstream's own check
        ("0.29.8", "1.0.0"),  # major version change, no upstream rule to apply
        ("dev", "0.29.8"),  # unparsable version
    ],
)
def test_allowed_refresh_records_new_version(tmp_path, recorded, new_version):
    """An allowed refresh succeeds and records the new version."""
    result, version_file = run_hook(tmp_path, new_version, recorded=recorded)

    assert result.returncode == 0, result.stderr
    assert version_file.read_text() == f"{new_version}\n"


@pytest.mark.parametrize("recorded, next_track", [("0.27.1", "0.28"), ("0.26.1", "0.27")])
def test_skipping_a_minor_version_is_refused(tmp_path, recorded, next_track):
    """A refresh that skips a minor version fails, names the next track and records nothing."""
    result, version_file = run_hook(tmp_path, "0.29.8", recorded=recorded)

    assert result.returncode == 1
    assert f"from {recorded} to 0.29.8" in result.stderr
    assert f"--channel={next_track}/stable" in result.stderr
    assert version_file.read_text() == f"{recorded}\n"


def test_recorded_version_wins_over_mounted_revisions(tmp_path):
    """The recorded version decides, even if a newer revision is still mounted."""
    result, _ = run_hook(
        tmp_path, "0.29.8", recorded="0.27.1", other_versions=["0.27.1", "0.28.0"]
    )

    assert result.returncode == 1


@pytest.mark.parametrize(
    "other_versions, allowed",
    [
        (["0.27.1"], False),
        (["0.26.1", "0.27.1"], False),
        (["0.28.0"], True),
        (["0.27.1", "0.28.0"], True),
        (["0.29.5"], True),
    ],
)
def test_without_recorded_version_uses_newest_mounted_revision(tmp_path, other_versions, allowed):
    """Installs from before the hook fall back to the newest other mounted revision."""
    result, version_file = run_hook(tmp_path, "0.29.8", other_versions=other_versions)

    assert (result.returncode == 0) is allowed, result.stderr
    assert version_file.exists() is allowed

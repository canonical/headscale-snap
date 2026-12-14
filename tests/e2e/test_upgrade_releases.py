# Copyright 2026 Canonical Ltd.

"""Checks for the release lookup that guards the channel upgrade test."""

from conftest import channel_version

RELEASES = {
    ("0.27", "stable", "amd64"): "0.27.1",
    ("0.27", "edge", "amd64"): "0.27.2",
    ("0.28", "edge", "amd64"): "0.28.0",
    ("0.28", "edge", "arm64"): "0.28.0",
}


def test_channel_with_its_own_release():
    assert channel_version(RELEASES, "0.27", "edge", "amd64") == "0.27.2"
    assert channel_version(RELEASES, "0.27", "stable", "amd64") == "0.27.1"


def test_empty_channel_follows_the_more_stable_one():
    # 0.27/candidate and 0.27/beta have no release, so they install 0.27/stable.
    assert channel_version(RELEASES, "0.27", "candidate", "amd64") == "0.27.1"
    assert channel_version(RELEASES, "0.27", "beta", "amd64") == "0.27.1"


def test_empty_channel_does_not_follow_a_less_stable_one():
    # Only 0.28/edge has a release: stable, candidate and beta stay empty.
    for risk in ("stable", "candidate", "beta"):
        assert channel_version(RELEASES, "0.28", risk, "amd64") is None


def test_release_is_looked_up_per_architecture():
    assert channel_version(RELEASES, "0.27", "edge", "arm64") is None
    assert channel_version(RELEASES, "0.28", "edge", "arm64") == "0.28.0"


def test_unknown_track_has_no_release():
    assert channel_version(RELEASES, "0.30", "edge", "amd64") is None

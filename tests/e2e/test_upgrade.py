# Copyright 2026 Canonical Ltd.

"""Channel upgrade test: refresh the Headscale snap one track at a time.

Headscale has to be upgraded one minor version at a time. This scenario installs
the snap from the first track, builds the usual tailnet on it, then refreshes
through the remaining tracks and repeats the checks from test_snap.py after
every refresh. The enrolled nodes are never re-registered in between.

A refresh has to work without anything an operator would do by hand, such as
editing config.yaml. If Headscale does not start after a refresh and a manual
step for that track is listed in MANUAL_CONFIG_REMOVALS, the test applies it and
carries on, so the rest of the upgrade path is still exercised, and then fails
with the manual step and the original Headscale log.

It only runs when HEADSCALE_UPGRADE_RISK is set, for example:

    HEADSCALE_UPGRADE_RISK=edge uv run --project tests/e2e pytest tests/e2e/test_upgrade.py

Set HEADSCALE_UPGRADE_SNAP to the absolute path of a locally built snap to use it
for the last track instead of the store channel.
"""

import json
import logging

import pytest
import test_snap
import yaml
from conftest import (
    HEADSCALE_CONFIG,
    TAILSCALE_HOSTS,
    UPGRADE_RISK,
    UPGRADE_SNAP,
    UPGRADE_TRACKS,
    E2EContext,
    lxc_exec,
    push,
    upgrade_channel,
    wait_command,
    wait_tailscale,
    write_remote,
)

logger = logging.getLogger(__name__)

pytestmark = pytest.mark.skipif(
    not UPGRADE_RISK, reason="set HEADSCALE_UPGRADE_RISK to run the channel upgrade test"
)

CHECKS = (
    test_snap.test_custom_derp,
    test_snap.test_magicdns,
    test_snap.test_underlay_isolation_and_overlay_ssh,
    test_snap.test_acl_and_port_rules,
    test_snap.test_derp_relay_and_verify_client_states,
)


# Configuration keys that stop Headscale from starting on a track and that the
# snap leaves in an existing config.yaml. Needing one of these is a defect of the
# snap (https://github.com/canonical/headscale-snap/issues/67): the test removes
# the keys only after the refresh has failed, and still reports a failure. Drop
# an entry once the snap handles the key itself.
MANUAL_CONFIG_REMOVALS = {
    "0.29": ("randomize_client_port",),
}

# Checks that cannot pass on a track because of a bug in that Headscale release
# itself, with or without an upgrade. Only list bugs upstream has confirmed, and
# never a problem of this snap: those have to fail the test.
KNOWN_UPSTREAM_BUGS = {
    "0.28": {
        # The check logs the tagged derper node out and enrolls it again. On
        # 0.28.0 that is rejected with "authkey already used"; fixed in 0.29.3.
        "test_derp_relay_and_verify_client_states": (
            "https://github.com/juanfont/headscale/issues/3371"
        ),
    },
}


def _run_checks(e2e: E2EContext, track: str) -> None:
    known_bugs = KNOWN_UPSTREAM_BUGS.get(track, {})
    for check in CHECKS:
        if check.__name__ in known_bugs:
            logger.warning(
                "skipped on %s: %s (%s)", track, check.__name__, known_bugs[check.__name__]
            )
            continue
        logger.info("check: %s", check.__name__)
        check(e2e)


def _snap_version(project: str) -> str:
    listing = lxc_exec(project, "headscale", ["snap", "list", "headscale"]).stdout
    return listing.splitlines()[-1].split()[1]


def _nodes(project: str) -> dict[str, str]:
    listing = lxc_exec(project, "headscale", ["headscale", "nodes", "list", "-o", "json"]).stdout
    return {str(node["id"]): node["name"] for node in json.loads(listing)}


def _remove_config_keys(e2e: E2EContext, track: str) -> list[str]:
    """Remove the keys listed for ``track`` from config.yaml and return those found."""
    config = yaml.safe_load(lxc_exec(e2e.project, "headscale", ["cat", HEADSCALE_CONFIG]).stdout)
    removed = [key for key in MANUAL_CONFIG_REMOVALS.get(track, ()) if key in config]
    if removed:
        for key in removed:
            del config[key]
        write_remote(
            e2e.project,
            "headscale",
            HEADSCALE_CONFIG,
            yaml.safe_dump(config, sort_keys=False),
            e2e.private_dir,
        )
    return removed


def _refresh(project: str, track: str) -> str:
    """Move Headscale to ``track`` and return a description of the snap source."""
    if UPGRADE_SNAP and track == UPGRADE_TRACKS[-1]:
        remote_snap = "/tmp/headscale-upgrade.snap"
        push(project, "headscale", UPGRADE_SNAP, remote_snap, "0600")
        try:
            lxc_exec(project, "headscale", ["snap", "install", "--dangerous", remote_snap])
        finally:
            lxc_exec(project, "headscale", ["rm", "-f", remote_snap], check=False)
        return f"local build {UPGRADE_SNAP}"

    channel = upgrade_channel(track)
    lxc_exec(project, "headscale", ["snap", "refresh", "headscale", f"--channel={channel}"])
    return channel


def _wait_headscale(project: str, channel: str) -> None:
    try:
        wait_command(
            project,
            "headscale",
            ["curl", "-fsS", "https://headscale.e2e.test/health"],
            "Headscale HTTPS endpoint",
        )
    except AssertionError as error:
        logs = lxc_exec(
            project, "headscale", ["snap", "logs", "headscale", "-n", "40"], check=False
        ).stdout
        raise AssertionError(
            f"Headscale did not come back after refreshing to {channel}. "
            f"Last service log lines:\n{logs}"
        ) from error


def test_first_track(e2e: E2EContext) -> None:
    """Confirm the tailnet works on the first track, before any refresh."""
    track = UPGRADE_TRACKS[0]
    version = _snap_version(e2e.project)
    assert version.startswith(f"{track}."), f"expected {track}.x, got {version}"
    logger.info("headscale %s from %s", version, upgrade_channel(track))
    _run_checks(e2e, track)


@pytest.mark.parametrize("track", UPGRADE_TRACKS[1:])
def test_refresh_to_track(e2e: E2EContext, track: str) -> None:
    """Refresh Headscale to the next track and confirm the tailnet still works.

    The nodes registered before the refresh must still be there afterwards, and
    every check from test_snap.py must pass without enrolling anything again.
    """
    project = e2e.project
    previous_version = _snap_version(project)
    nodes = _nodes(project)
    assert nodes, "no nodes registered before the refresh"

    source = _refresh(project, track)
    manual_step = ""
    try:
        _wait_headscale(project, source)
    except AssertionError as error:
        removed = _remove_config_keys(e2e, track)
        if not removed:
            raise
        manual_step = (
            f"Refreshing to {source} only works after a manual step: "
            f"removing {', '.join(removed)} from config.yaml.\n\n"
            f"Failure before the manual step:\n{error}"
        )
        logger.error("%s", manual_step)
        # The service may have exhausted its start limit while it kept failing.
        lxc_exec(
            project,
            "headscale",
            ["systemctl", "reset-failed", "snap.headscale.headscaled.service"],
            check=False,
        )
        lxc_exec(project, "headscale", ["snap", "restart", "headscale"])
        _wait_headscale(project, f"{source} with {', '.join(removed)} removed")

    version = _snap_version(project)
    assert version.startswith(f"{track}."), (
        f"expected {track}.x from {source}, got {version}; "
        "if the snap moved to a new track, add it to HEADSCALE_UPGRADE_TRACKS"
    )
    logger.info("headscale %s -> %s (%s)", previous_version, version, source)

    for host in TAILSCALE_HOSTS:
        wait_tailscale(project, host)
    assert _nodes(project) == nodes, "the registered nodes changed across the refresh"

    _run_checks(e2e, track)

    if manual_step:
        pytest.fail(f"Every check passed, but only after a manual step.\n\n{manual_step}")

# ABOUTME: End-to-end tests of the picture of the screen on iOS 16, and of the preparation that it needs.
# ABOUTME: iOS 17 and later use a tunnel that the simulated iPhone does not have, so that path is not covered.
from pathlib import Path

import pytest
from commands import run
from simulator import SimulatedIPhone


@pytest.fixture
def old_iphone(iphone: SimulatedIPhone) -> SimulatedIPhone:
    iphone.values["ProductVersion"] = "16.7"
    return iphone


def test_the_screen_is_saved(old_iphone: SimulatedIPhone, tmp_path: Path) -> None:
    run("screen", "save", tmp_path / "screen.png")
    assert (tmp_path / "screen.png").read_bytes() == old_iphone.screen
    assert "already exists" in run("screen", "save", tmp_path / "screen.png", code=1).stderr


def test_a_device_that_is_not_prepared_is_explained(old_iphone: SimulatedIPhone, tmp_path: Path) -> None:
    old_iphone.image_mounted = False
    assert "screen prepare" in run("screen", "save", tmp_path / "screen.png", code=1).stderr
    assert not (tmp_path / "screen.png").exists()


def test_the_preparation_shows_the_setting_for_developer_mode(old_iphone: SimulatedIPhone) -> None:
    assert "ready" in run("screen", "prepare").stderr
    old_iphone.image_mounted = old_iphone.developer_mode = False
    assert "Privacy & Security" in run("screen", "prepare", code=1).stderr
    assert old_iphone.developer_mode_revealed is True

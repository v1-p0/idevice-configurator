# ABOUTME: End-to-end tests of the wallpaper of a supervised device and of provisioning profiles.
# ABOUTME: Both run the real command against the simulated iPhone.
import json
import plistlib
from pathlib import Path

from commands import run
from simulator import SimulatedIPhone

PNG = b"\x89PNG\r\n\x1a\npicture"


def supervised(iphone: SimulatedIPhone) -> None:
    run("identity", "create", "home", "--organization", "Home")
    run("supervise", "--identity", "home")
    assert iphone.supervisor_certificates


def test_the_wallpaper_is_set_on_a_supervised_device(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    supervised(iphone)
    picture = tmp_path / "picture.png"
    picture.write_bytes(PNG)
    run("wallpaper", picture, "--identity", "home")
    run("wallpaper", picture, "--identity", "home", "--screen", "lock")
    assert iphone.wallpapers == [(3, PNG), (1, PNG)]


def test_a_wallpaper_must_be_a_picture_and_the_identity_must_match(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    run("identity", "create", "home", "--organization", "Home")
    picture = tmp_path / "picture.png"
    picture.write_bytes(PNG)
    assert "not supervised" in run("wallpaper", picture, "--identity", "home", code=1).stderr
    picture.write_bytes(b"GIF89a")
    assert "PNG or JPEG" in run("wallpaper", picture, "--identity", "home", code=1).stderr
    assert iphone.wallpapers == []


def test_provisioning_profiles_are_installed_listed_and_removed(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "team.mobileprovision"
    # The real file is a signed envelope around the property list.
    file.write_bytes(b"\x30\x82" + plistlib.dumps({"UUID": "AB-1", "Name": "Team"}) + b"\x00sig")
    run("provisioning", "install", file)
    listed = json.loads(run("--json", "provisioning", "list").stdout)
    assert listed == [{"uuid": "AB-1", "name": "Team", "expires": ""}]
    assert "not installed" in run("provisioning", "remove", "AB-2", code=1).stderr
    run("provisioning", "remove", "AB-1")
    assert iphone.provisioning == {}

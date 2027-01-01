# ABOUTME: End-to-end tests of blueprints: sets of profiles, apps, a wallpaper and a home screen for many devices.
# ABOUTME: They run the real command, and apply the blueprint to the simulated iPhone.
import json
import plistlib
from pathlib import Path

import pytest
from commands import run
from simulator import SimulatedIPhone, SimulatedUsbmuxd
from system import is_private

from idevice_configurator import profiles

PNG = b"\x89PNG\r\n\x1a\npicture"
LAYOUT = [[{"displayIdentifier": "com.example.notes"}]]


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    contents = {
        "restrict.mobileconfig": profiles.restrictions(["allowCamera"], []),
        "alone.mobileconfig": profiles.kiosk("com.example.notes"),
        "notes.ipa": b"PK\x05\x06" + bytes(18),
        "picture.png": PNG,
        "layout.plist": plistlib.dumps(LAYOUT),
    }
    folder = tmp_path / "files"
    folder.mkdir()
    for name, content in contents.items():
        (folder / name).write_bytes(content)
    return {name: folder / name for name in contents}


def supervise(*devices: SimulatedIPhone) -> None:
    run("identity", "create", "home", "--organization", "Home")
    for device in devices:
        run("--udid", device.udid, "supervise", "--identity", "home")


def test_a_blueprint_is_created_filled_and_applied(iphone: SimulatedIPhone, files: dict[str, Path]) -> None:
    supervise(iphone)
    run("blueprint", "create", "class")
    run("blueprint", "add", "class", *files.values())
    listed = json.loads(run("--json", "blueprint", "show", "class").stdout)
    assert {(row["kind"], row["name"]) for row in listed} == {
        ("profile", "restrict.mobileconfig"),
        ("profile", "alone.mobileconfig"),
        ("app", "notes.ipa"),
        ("wallpaper", "wallpaper.png"),
        ("home screen", "home-screen.plist"),
    }
    assert all(is_private(Path(row["path"])) for row in listed)
    result = run("blueprint", "apply", "class", "--identity", "home")
    # The profile that locks the device to one app is the last step, because it can block the others.
    assert result.stderr.splitlines()[-2:] == ["Profile: alone.mobileconfig", "The blueprint is applied."]
    assert "com.example.installed" in iphone.apps
    assert iphone.home_screen == LAYOUT
    assert iphone.wallpapers == [(3, PNG)]
    assert set(iphone.profiles) == {"idevice-configurator.restrictions", "idevice-configurator.kiosk"}
    assert iphone.prompted_installs == 0


def test_it_is_applied_to_all_devices(
    iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, files: dict[str, Path], tmp_path: Path
) -> None:
    second = SimulatedIPhone(tmp_path, "00008110-0000000000000002")
    usbmuxd.devices.append(second)
    supervise(iphone, second)
    run("blueprint", "create", "class")
    run("blueprint", "add", "class", files["restrict.mobileconfig"])
    run("--all-devices", "blueprint", "apply", "class", "--identity", "home")
    assert set(iphone.profiles) == set(second.profiles) == {"idevice-configurator.restrictions"}


def test_a_failed_step_does_not_stop_the_others(iphone: SimulatedIPhone, files: dict[str, Path]) -> None:
    supervise(iphone)
    del iphone.services["com.apple.mobile.installation_proxy"]
    run("blueprint", "create", "class")
    run("blueprint", "add", "class", files["notes.ipa"], files["restrict.mobileconfig"])
    result = run("blueprint", "apply", "class", "--identity", "home", code=1)
    assert "1 of 2 steps failed: notes.ipa" in result.stderr
    assert set(iphone.profiles) == {"idevice-configurator.restrictions"}


def test_nothing_is_changed_when_a_step_cannot_work(iphone: SimulatedIPhone, files: dict[str, Path]) -> None:
    run("blueprint", "create", "class")
    assert "is empty" in run("blueprint", "apply", "class", code=1).stderr
    run("blueprint", "add", "class", files["notes.ipa"], files["picture.png"])
    assert "wallpaper needs an identity" in run("blueprint", "apply", "class", code=1).stderr
    run("blueprint", "remove", "class", "wallpaper.png")
    run("blueprint", "add", "class", files["restrict.mobileconfig"], files["alone.mobileconfig"])
    assert "one profile at a time" in run("blueprint", "apply", "class", code=1).stderr
    rows = json.loads(run("--json", "blueprint", "show", "class").stdout)
    path = next(row["path"] for row in rows if row["name"] == "alone.mobileconfig")
    run("profile", "drop", path, 1)
    run("blueprint", "remove", "class", "restrict.mobileconfig")
    assert "no settings" in run("blueprint", "apply", "class", code=1).stderr
    assert "com.example.installed" not in iphone.apps
    assert iphone.profiles == {}


def test_a_device_with_another_supervisor_is_not_changed(iphone: SimulatedIPhone, files: dict[str, Path]) -> None:
    run("identity", "create", "home", "--organization", "Home")
    run("blueprint", "create", "class")
    run("blueprint", "add", "class", files["notes.ipa"], files["restrict.mobileconfig"])
    assert "not supervised" in run("blueprint", "apply", "class", "--identity", "home", code=1).stderr
    assert "com.example.installed" not in iphone.apps


def test_wrong_files_and_names_are_refused(home: Path, files: dict[str, Path], tmp_path: Path) -> None:
    del home
    run("blueprint", "create", "class")
    assert "already exists" in run("blueprint", "create", "class", code=1).stderr
    assert "Invalid blueprint name" in run("blueprint", "create", "../class", code=1).stderr
    assert "does not exist" in run("blueprint", "show", "other", code=1).stderr
    text = tmp_path / "notes.txt"
    text.write_text("x")
    assert ".mobileconfig" in run("blueprint", "add", "class", text, code=1).stderr
    for suffix, message in (("mobileconfig", "not a config"), ("ipa", "not an app"), ("png", "PNG or JPEG")):
        wrong = text.rename(text.with_suffix(f".{suffix}"))
        assert message in run("blueprint", "add", "class", wrong, code=1).stderr
        text = wrong
    wrong = text.rename(text.with_suffix(".plist"))
    assert "home screen" in run("blueprint", "add", "class", wrong, code=1).stderr
    run("blueprint", "add", "class", files["notes.ipa"])
    assert "already" in run("blueprint", "add", "class", files["notes.ipa"], code=1).stderr
    assert "../notes.ipa" in run("blueprint", "remove", "class", "../notes.ipa", code=1).stderr


def test_a_second_picture_replaces_the_first(home: Path, files: dict[str, Path], tmp_path: Path) -> None:
    del home
    photo = tmp_path / "photo.JPG"
    photo.write_bytes(b"\xff\xd8\xffphoto")
    run("blueprint", "create", "class")
    run("blueprint", "add", "class", files["picture.png"], photo)
    (row,) = json.loads(run("--json", "blueprint", "show", "class").stdout)
    assert row["name"] == "wallpaper.jpg"
    assert Path(row["path"]).read_bytes() == photo.read_bytes()


def test_blueprints_are_listed_and_deleted(home: Path, files: dict[str, Path]) -> None:
    del home
    assert run("blueprint", "list").stdout == ""
    run("blueprint", "create", "class")
    run("blueprint", "create", "Office")
    run("blueprint", "add", "class", files["notes.ipa"])
    assert json.loads(run("--json", "blueprint", "list").stdout) == [
        {"name": "class", "items": 1},
        {"name": "Office", "items": 0},
    ]
    run("blueprint", "delete", "class")
    assert [row["name"] for row in json.loads(run("--json", "blueprint", "list").stdout)] == ["Office"]


def test_a_signed_profile_can_be_in_a_blueprint(home: Path, tmp_path: Path) -> None:
    del home
    signed = tmp_path / "signed.mobileconfig"
    signed.write_bytes(b"\x30\x82\x01\x00signed")
    run("blueprint", "create", "class")
    run("blueprint", "add", "class", signed)
    assert "signed.mobileconfig" in run("blueprint", "show", "class").stdout

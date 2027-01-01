# ABOUTME: End-to-end tests of the commands for what the pages of the desktop app show: details, photos, files, records.
# ABOUTME: They run the installed command against the simulated iPhone and against saved backups.
import io
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import photo_library
import pytest
from backup_factory import BackupFile, changed, contacts_database, create_backup, sms_database
from commands import COMMAND, run
from PIL import Image
from programs import install_program
from simulator import SimulatedIPhone, SimulatedUsbmuxd
from system import INTERRUPTIBLE, press_control_c

from idevice_configurator import profiles
from idevice_configurator.gui import settings


def rows(*arguments: object, stdin: str = "") -> Any:
    return json.loads(run("--json", *arguments, stdin=stdin).stdout)


def picture() -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (64, 36), "red").save(data, "JPEG")
    return data.getvalue()


def start(*arguments: object) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [str(COMMAND), *map(str, arguments)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        **INTERRUPTIBLE,
    )


def stop(process: subprocess.Popen[str]) -> tuple[str, str]:
    press_control_c(process)
    output, errors = process.communicate(timeout=20)
    assert process.returncode == 130, errors
    return output, errors


# The page Overview and the nerd stats


def test_the_storage_is_shown_by_type(iphone: SimulatedIPhone) -> None:
    del iphone
    space = rows("storage")
    assert space["photos"] > 0
    assert space["apps"] > 0
    assert space["capacity"] == space["free"] + space["photos"] + space["apps"] + space["other"]


def test_the_details_hide_private_values(iphone: SimulatedIPhone) -> None:
    serial = str(iphone.values["SerialNumber"])
    iphone.values["FromTheNextIOS"] = "surprise"
    result = run("details")
    assert "Response time" in result.stdout
    assert "pymobiledevice3" in result.stdout
    assert serial not in result.stdout
    assert "surprise" not in result.stdout
    assert "--private" in result.stderr
    assert serial not in run("--json", "details").stdout
    found = {row["key"]: row["value"] for row in rows("details", "--private")}
    assert found["SerialNumber"] == serial
    assert found["FromTheNextIOS"] == "surprise"


def test_the_battery_is_watched_until_the_user_stops(iphone: SimulatedIPhone) -> None:
    del iphone
    process = start("battery", "--watch")
    assert process.stdout is not None
    assert process.stdout.readline().startswith("Battery")
    stop(process)


def test_the_known_devices_come_from_the_app(home: Path) -> None:
    del home
    assert "did not connect" in run("devices", "--known").stderr
    settings.save(settings.Settings("", {"UDID-1": "Kitchen"}))
    assert rows("devices", "--known") == [{"udid": "UDID-1", "name": "Kitchen"}]


def test_the_speed_is_shown_at_the_end(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.media / "large.bin").write_bytes(bytes(3_000_000))
    result = run("--stats", "files", "pull", "/large.bin", tmp_path / "copy.bin")
    assert "Moved 3." in result.stderr
    assert "MB/s" in result.stderr


def test_the_connection_is_watched_and_losses_are_counted(iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd) -> None:
    del iphone
    (found,) = rows("connection")
    assert (found["type"], found["lost"]) == ("Cable", 0)
    assert float(found["response_ms"]) > 0
    process = start("connection", "--watch")
    assert process.stdout is not None
    assert process.stderr is not None
    assert process.stdout.readline().endswith("\t0\n")
    attached = usbmuxd.devices.copy()
    usbmuxd.devices.clear()
    usbmuxd.drop_connections()
    assert "The connection is lost" in process.stderr.readline()
    usbmuxd.devices.extend(attached)
    assert process.stdout.readline().endswith("\t1\n")
    stop(process)
    usbmuxd.devices.clear()
    assert "No device" in run("connection", "--watch", code=1).stderr


def test_the_settings_of_the_app_are_changed(home: Path) -> None:
    before = {"backup_folder": str(home / "iPhone Backups"), "keep_awake": True, "nerd_stats": False}
    assert rows("settings", "show") == before
    run("settings", "set", "--keep-awake", "off", "--nerd-stats", "on", "--backup-folder", home / "b")
    assert settings.load() == settings.Settings(str(home / "b"), {}, keep_awake=False, nerd_stats=True)
    run("settings", "set", "--keep-awake", "on")
    assert rows("settings", "show") == before | {"backup_folder": str(home / "b"), "nerd_stats": True}


def test_the_progress_shows_the_speed(library: SimulatedIPhone, tmp_path: Path) -> None:
    del library
    result = run("--stats", "photos", "copy", tmp_path / "copies")
    assert "100%" in result.stderr
    assert result.stderr.count("MB/s") > 1
    assert "MB/s" not in run("photos", "copy", tmp_path / "others").stderr


def test_a_device_on_the_network_stays_awake(wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path) -> None:
    device, address = wifi_iphone
    (device.media / "a.txt").write_text("hi")
    network = ("--udid", device.udid, "--host", address)
    run(*network, "--stay-awake", "files", "pull", "/a.txt", tmp_path / "a.txt")
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "hi"
    assert device.assertions
    assert "without --all-devices" in run("--stay-awake", "--all-devices", "wifi", "on", code=1).stderr


# The page Photos


@pytest.fixture
def library(iphone: SimulatedIPhone) -> SimulatedIPhone:
    photo_library.fill(iphone.media, picture())
    return iphone


@pytest.mark.usefixtures("library")
def test_the_photos_are_listed_by_kind_and_day() -> None:
    assert [row["path"].rpartition("/")[2] for row in rows("photos", "list")] == [
        "IMG_0004.HEIC",
        "IMG_0003.MOV",
        "IMG_0002.PNG",
        "IMG_0001.JPG",
    ]
    assert [row["kind"] for row in rows("photos", "list", "--kind", "videos")] == ["video"]
    assert [row["kind"] for row in rows("photos", "list", "--kind", "photos", "--from", "2026-01-01")] == ["live"]
    formats = {row["format"]: row["files"] for row in rows("photos", "list", "--formats")}
    assert formats == {"HEIC": 1, "MOV": 2, "AAE": 1, "PNG": 1, "JPG": 1}


@pytest.mark.usefixtures("library")
def test_chosen_photos_are_copied_with_all_their_files(tmp_path: Path) -> None:
    folder = tmp_path / "copies"
    run("photos", "copy", folder, "IMG_0004.HEIC", "/DCIM/100APPLE/IMG_0001.JPG")
    names = {"IMG_0004.HEIC", "IMG_0004.MOV", "IMG_0004.AAE", "IMG_0001.JPG"}
    assert {path.name for path in folder.iterdir()} == names
    assert "4 files were already there" in run("photos", "copy", folder, "IMG_0004.HEIC", "IMG_0001.JPG").stderr
    assert "IMG_9.JPG" in run("photos", "copy", folder, "IMG_9.JPG", code=1).stderr
    assert "No photos match" in run("photos", "copy", folder, "--from", "2030-01-01", code=1).stderr


def test_a_photo_is_saved_as_a_picture(library: SimulatedIPhone, tmp_path: Path) -> None:
    photo_library.add(library.media, "100APPLE/IMG_0009.JPG", photo_library.datetime(2026, 1, 1), picture())
    for name in ("IMG_0009.JPG", "IMG_0003.MOV"):
        with Image.open(io.BytesIO(saved(name, tmp_path / f"{name}.jpg"))) as image:
            assert image.size == (64, 36)
    assert "damaged" in run("photos", "show", "IMG_0001.JPG", tmp_path / "x.jpg", code=1).stderr
    assert "No photo" in run("photos", "show", "missing", tmp_path / "x.jpg", code=1).stderr
    photo_library.add(library.media, "101APPLE/IMG_0009.JPG", photo_library.datetime(2026, 1, 2), picture())
    assert "Use a path" in run("photos", "show", "IMG_0009.JPG", tmp_path / "x.jpg", code=1).stderr


def saved(name: str, file: Path) -> bytes:
    run("photos", "show", name, file)
    return file.read_bytes()


# The pages Apps and Files


def test_apps_have_details_and_an_icon(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.apps["com.example.notes"] |= {"CFBundleVersion": "77", "MinimumOSVersion": "17.0"}
    iphone.icons["com.example.notes"] = b"\x89PNG icon"
    (app,) = [row for row in rows("apps", "list", "--details") if row["identifier"] == "com.example.notes"]
    assert (app["CFBundleVersion"], app["MinimumOSVersion"]) == ("77", "17.0")
    assert (app["StaticDiskUsage"], app["DynamicDiskUsage"]) == (1_500_000_000, 500_000_000)
    run("apps", "icon", "com.example.notes", tmp_path / "icon.png")
    assert (tmp_path / "icon.png").read_bytes() == b"\x89PNG icon"
    assert "no icon" in run("apps", "icon", "com.example.missing", tmp_path / "x.png", code=1).stderr


def test_folders_are_made_and_renamed(iphone: SimulatedIPhone) -> None:
    run("files", "mkdir", "/Books")
    run("files", "mkdir", "Books/Old")
    (iphone.media / "Books/a.txt").write_text("hello")
    run("files", "rename", "/Books/a.txt", "b.txt")
    assert (iphone.media / "Books/b.txt").read_text(encoding="utf-8") == "hello"
    folder, file = rows("files", "ls", "/Books", "--long")
    assert (folder["name"], folder["folder"]) == ("Old", True)
    assert (file["name"], file["folder"], file["size"]) == ("b.txt", False, 5)
    assert "file\t5" in run("files", "ls", "/Books", "--long").stdout
    assert "already has" in run("files", "mkdir", "/Books", code=1).stderr
    assert "already has" in run("files", "rename", "/Books/b.txt", "Old", code=1).stderr
    (iphone.media / "DCIM").mkdir()
    assert "iOS needs" in run("files", "rename", "/DCIM", "x", code=1).stderr


# The page Data


@pytest.fixture
def backup(tmp_path: Path) -> Path:
    return create_backup(tmp_path / "saved", [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())], "secret")


def test_messages_are_shown_by_chat_and_searched(backup: Path) -> None:
    chats = {row["chat"]: row["messages"] for row in rows("messages", "chats", backup, stdin="secret\n")}
    assert list(chats) == ["Family", "+420111222333"]
    (dinner,) = rows("messages", "show", backup, "--search", "DINNER", stdin="secret\n")
    assert dinner["text"] == "Dinner?"
    family = rows("messages", "show", backup, "--chat", "Family", stdin="secret\n")
    assert len(family) == chats["Family"]
    text = run("messages", "show", backup, "--search", "dinner", stdin="secret\n").stdout
    assert "Dinner?" in text
    assert "None" not in text
    assert "No records match" in run("messages", "show", backup, "--search", "zzz", stdin="secret\n").stderr


def test_one_file_of_a_backup_is_found_and_extracted(backup: Path, tmp_path: Path) -> None:
    (found,) = rows("backup", "files", backup, "--search", "SMS.DB", stdin="secret\n")
    name = f"{found['domain']}/{found['path']}"
    run("backup", "extract", backup, tmp_path / "out", "--file", name, stdin="secret\n")
    assert (tmp_path / "out" / name).read_bytes() == sms_database()
    again = run("backup", "extract", backup, tmp_path / "out", "--file", name, stdin="secret\n", code=1)
    assert "already exists" in again.stderr
    missing = run("backup", "extract", backup, tmp_path / "out", "--file", "HomeDomain/x", stdin="secret\n", code=1)
    assert "1 file not in the backup" in missing.stderr


def test_the_pictures_of_contacts_are_saved(tmp_path: Path) -> None:
    book = "Library/AddressBook/AddressBook"
    images = changed(contacts_database(), "CREATE TABLE ABThumbnailImage (record_id, format, data BLOB)")
    images = changed(images, "INSERT INTO ABThumbnailImage VALUES (1, 0, ?)", picture())
    # A name comes from the device, so it must not lead out of the folder.
    people = changed(contacts_database(), "UPDATE ABPerson SET First = ? WHERE ROWID = 1", "../Jana")
    files = [
        BackupFile("HomeDomain", f"{book}.sqlitedb", people),
        BackupFile("HomeDomain", f"{book}Images.sqlitedb", images),
    ]
    saved_backup = create_backup(tmp_path / "contacts", files)
    assert "Saved 1 file" in run("contacts", "pictures", saved_backup, tmp_path / "faces").stderr
    (face,) = (tmp_path / "faces").iterdir()
    assert face.name == "_Jana Nováková 1.jpg"
    assert face.read_bytes() == picture()


# The pages Backup, Manage and Blueprints


def test_the_state_of_the_automatic_backups(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = home / "bin/systemctl"
    program.parent.mkdir()
    install_program(program, '#!/bin/sh\ncase "$*" in *show*timer*) echo NextElapseUSecRealtime=Tue 20:00;; esac\n')
    monkeypatch.setenv("PATH", f"{program.parent}{os.pathsep}{os.environ['PATH']}")
    assert rows("backup", "status") == {"Schedule": "off"}
    run("backup", "schedule", home / "backups", "--every", "weekly")
    state = rows("backup", "status")
    assert (state["Schedule"], state["Next start"]) == ("weekly", "Tue 20:00")
    assert "Last backup" not in state


def test_a_backup_is_described(backup: Path, tmp_path: Path) -> None:
    assert rows("backup", "info", backup)["Encrypted"] == "Yes"
    assert "not a folder" in run("backup", "info", tmp_path / "missing", code=1).stderr


def test_the_state_of_the_encryption(iphone: SimulatedIPhone) -> None:
    assert rows("backup", "encryption", "status") == {"encrypted": False}
    iphone.will_encrypt = True
    assert rows("backup", "encryption", "status") == {"encrypted": True}


def test_the_certificate_of_an_identity_is_shown(home: Path) -> None:
    del home
    run("identity", "create", "work", "--organization", "Example Org")
    shown = rows("identity", "show", "work")
    assert shown["organization"] == "Example Org"
    assert len(shown["sha256"]) == 64
    assert shown["valid_until"] > "2030"


def test_settings_are_searched_and_entries_change_their_order(tmp_path: Path) -> None:
    file = tmp_path / "a.mobileconfig"
    file.write_bytes(profiles.kiosk("com.example.notes"))
    found = rows("profile", "search", file, "camera")
    assert any(row["key"] == "allowCamera" and row["number"] == "" for row in found)
    assert "No setting" in run("profile", "search", file, "zzzz").stderr
    page = tmp_path / "b.mobileconfig"
    run("profile", "create", page, "Home")
    entries = ("Pages.0.0.Type=Application", "Pages.0.0.BundleID=com.a", "Pages.0.1.Type=Application")
    run("profile", "add", page, "home-screen-layout", *entries, "Pages.0.1.BundleID=com.b")
    run("profile", "raise", page, "1", "Pages.0.1")
    _, part = rows("profile", "show", page)
    assert [app["BundleID"] for app in part["settings"]["Pages"][0]] == ["com.b", "com.a"]
    assert "first entry" in run("profile", "raise", page, "1", "Pages.0.0", code=1).stderr
    assert "number" in run("profile", "raise", page, "1", "Pages", code=1).stderr


def test_the_home_screen_goes_into_a_blueprint(iphone: SimulatedIPhone) -> None:
    del iphone
    run("blueprint", "create", "class")
    run("blueprint", "add-home-screen", "class")
    assert [row["kind"] for row in rows("blueprint", "show", "class")] == ["home screen"]


# The page Tools


def test_the_screen_is_followed_until_the_user_stops(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.values["ProductVersion"] = "16.7"
    file = tmp_path / "screen.png"
    process = start("screen", "watch", file, "--every", "0.05")
    assert process.stderr is not None
    assert "Ctrl+C" in process.stderr.readline()
    assert file.read_bytes() == iphone.screen
    stop(process)
    assert [path.name for path in tmp_path.glob("*screen*")] == ["screen.png"]
    assert "already exists" in run("screen", "watch", file, code=1).stderr
    assert "above 0" in run("screen", "watch", file, "--every", "0", code=2).stderr


def test_the_lock_screen_is_saved(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.lock_screen = b"\x89PNG wallpaper"
    run("screen", "lock-screen", tmp_path / "lock.png")
    assert (tmp_path / "lock.png").read_bytes() == b"\x89PNG wallpaper"

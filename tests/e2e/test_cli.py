# ABOUTME: End-to-end tests: the installed idevice-configurator command, run as a user runs it, with a simulated iPhone.
# ABOUTME: Nothing in the command is replaced. Only the usbmuxd socket address points at the simulator.
import json
import os
import plistlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from backup_factory import BackupFile, calls_database, contacts_database, create_backup, sms_database
from commands import COMMAND, run
from simulator import SimulatedIPhone, SimulatedUsbmuxd
from system import NO_USBMUXD, in_console, is_private

if sys.platform != "win32":
    import pty


def test_supervision_workflow(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.setup_done = True
    run("identity", "create", "work", "--organization", "Example Org")
    assert "Example Org" in run("identity", "list").stdout

    assert "erase" in run("supervise", "--identity", "work", code=1).stderr
    assert "does not match" in run("erase", "--confirm", "wrong", code=1).stderr
    assert not iphone.erased
    run("erase", "--confirm", iphone.udid)
    assert iphone.erased

    run("supervise", "--identity", "work")
    status = json.loads(run("--json", "status").stdout)
    assert status == {"supervised": True, "organization": "Example Org", "mdm_enrolled": False}

    kiosk = tmp_path / "kiosk.mobileconfig"
    run("profile", "kiosk", "com.example.notes", "--output", kiosk)
    run("profile", "install", kiosk, "--identity", "work")
    assert iphone.prompted_installs == 0
    (installed,) = json.loads(run("--json", "profile", "list").stdout)
    run("profile", "remove", installed["identifier"], "--identity", "work")
    assert iphone.profiles == {}
    assert "not installed" in run("profile", "remove", installed["identifier"], code=1).stderr


def test_unactivated_device_is_not_supervised_without_consent(iphone: SimulatedIPhone) -> None:
    iphone.activation_state = "Unactivated"
    run("identity", "create", "work", "--organization", "Example Org")
    assert "--activate" in run("supervise", "--identity", "work", code=1).stderr
    assert iphone.cloud_configuration is None


def test_restrictions_profile_is_installed_with_a_prompt_when_no_identity_is_given(
    iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    output = tmp_path / "r.mobileconfig"
    run("profile", "restrictions", "--deny", "allowCamera", "--deny", "allowSafari", "--output", output)
    result = run("profile", "install", output)
    assert "approve" in result.stderr
    assert iphone.prompted_installs == 1
    (profile,) = iphone.profiles.values()
    assert profile["PayloadContent"][0]["allowSafari"] is False


def test_devices_and_info(iphone: SimulatedIPhone) -> None:
    assert iphone.udid in run("devices").stdout
    assert json.loads(run("--json", "info").stdout)["ProductVersion"] == "18.5"


@pytest.mark.usefixtures("usbmuxd")
def test_no_device_is_a_clear_error() -> None:
    assert "No device" in run("info", code=1).stderr


@pytest.mark.usefixtures("home")
def test_missing_usbmuxd_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USBMUXD_SOCKET_ADDRESS", NO_USBMUXD)
    assert "usbmuxd" in run("devices", code=1).stderr


def test_apps(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    listed = run("apps", "list").stdout
    assert "com.example.notes" in listed
    assert "com.apple.Preferences" not in listed
    assert "com.apple.Preferences" in run("apps", "list", "--system").stdout
    run("apps", "uninstall", "com.example.notes")
    assert "com.example.notes" not in iphone.apps
    package = tmp_path / "app.ipa"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("Payload/App.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "com.example.installed"}))
    run("apps", "install", package)
    assert "com.example.installed" in iphone.apps


def test_files_and_photos(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.media / "DCIM/100APPLE").mkdir(parents=True)
    (iphone.media / "DCIM/100APPLE/IMG_0001.HEIC").write_bytes(b"photo")
    assert "100APPLE" in run("files", "ls", "/DCIM").stdout
    run("photos", "pull", tmp_path / "photos")
    assert (tmp_path / "photos/DCIM/100APPLE/IMG_0001.HEIC").read_bytes() == b"photo"

    note = tmp_path / "note.txt"
    note.write_text("hi")
    run("files", "push", note, "/note.txt")
    assert (iphone.media / "note.txt").read_text(encoding="utf-8") == "hi"
    run("files", "pull", "/note.txt", tmp_path / "copy.txt")
    assert (tmp_path / "copy.txt").read_text(encoding="utf-8") == "hi"
    run("files", "rm", "/note.txt")
    assert not (iphone.media / "note.txt").exists()
    assert "missing" in run("files", "pull", "/missing", tmp_path / "x", code=1).stderr


def test_backup_restore_and_message_export(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    files = [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())]
    create_backup(iphone.backup_source, files, "secret")
    (iphone.media / "iTunes_Control").mkdir()
    backups = tmp_path / "backups"

    assert "42%" in run("backup", "create", backups).stderr
    assert is_private(backups)
    directory = backups / iphone.udid
    assert (directory / "Manifest.db").read_bytes() == (iphone.backup_source / "Manifest.db").read_bytes()

    output = tmp_path / "messages.jsonl"
    run("messages", "export", directory, output, stdin="secret\n")
    lines = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert [line["text"] for line in lines][::2] == ["Hello", "Dinner?"]
    assert is_private(output)
    assert "already exists" in run("messages", "export", directory, output, stdin="secret\n", code=1).stderr

    run("backup", "extract", directory, tmp_path / "out", "--domain", "HomeDomain", stdin="secret\n")
    assert (tmp_path / "out/HomeDomain/Library/SMS/sms.db").read_bytes() == files[0].data

    assert "does not unlock" in run("backup", "restore", backups, "--confirm", iphone.udid, stdin="no\n", code=1).stderr
    assert iphone.restore_options is None
    run("backup", "restore", backups, "--confirm", iphone.udid, stdin="secret\n")
    assert iphone.restore_options is not None
    assert iphone.restore_options["Password"] == "secret"
    assert iphone.restored_manifest == (directory / "Manifest.plist").read_bytes()


def test_backup_encryption_can_be_enabled_and_disabled(iphone: SimulatedIPhone) -> None:
    assert "do not match" in run("backup", "encryption", "enable", stdin="a\nb\n", code=1).stderr
    run("backup", "encryption", "enable", stdin="secret\nsecret\n")
    assert iphone.will_encrypt
    run("backup", "encryption", "disable", stdin="secret\n")
    assert iphone.backup_passwords == [("", "secret"), ("secret", "")]


def test_supervised_pairing(iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd) -> None:
    run("identity", "create", "work", "--organization", "Example Org")
    run("supervise", "--identity", "work")
    iphone.trusted = False
    run("pair", "--identity", "work")
    assert iphone.udid in usbmuxd.pair_records


@pytest.mark.parametrize("path", ["/", "", "//", "/DCIM/.."])
def test_the_whole_media_folder_cannot_be_deleted(iphone: SimulatedIPhone, path: str) -> None:
    (iphone.media / "DCIM").mkdir()
    assert "whole media folder" in run("files", "rm", path, code=1).stderr
    assert (iphone.media / "DCIM").is_dir()


def test_contacts_and_calls_export_from_an_encrypted_backup(tmp_path: Path) -> None:
    files = [
        BackupFile("HomeDomain", "Library/AddressBook/AddressBook.sqlitedb", contacts_database()),
        BackupFile("HomeDomain", "Library/CallHistoryDB/CallHistory.storedata", calls_database()),
    ]
    backup = create_backup(tmp_path / "b", files, "secret")
    contacts, calls = tmp_path / "contacts.jsonl", tmp_path / "calls.jsonl"
    run("contacts", "export", backup, contacts, stdin="secret\n")
    run("calls", "export", backup, calls, stdin="secret\n")
    assert json.loads(contacts.read_text(encoding="utf-8").splitlines()[0])["last_name"] == "Nováková"
    assert len(calls.read_text(encoding="utf-8").splitlines()) == 3
    assert is_private(calls)


def test_missing_call_history_explains_that_the_backup_must_be_encrypted(tmp_path: Path) -> None:
    backup, output = create_backup(tmp_path / "b", []), tmp_path / "calls.jsonl"
    assert "encrypted" in run("calls", "export", backup, output, code=1).stderr
    assert not output.exists()


def test_progress_on_a_terminal_leaves_the_next_message_on_its_own_line(
    iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    create_backup(iphone.backup_source, [])
    if sys.platform == "win32":
        lines = in_console(COMMAND, "backup", "create", tmp_path / "b")
        assert lines[lines.index("42%") + 1].startswith("Backup complete")
        return
    reader, terminal = pty.openpty()
    subprocess.run([str(COMMAND), "backup", "create", str(tmp_path / "b")], stderr=terminal, timeout=60, check=True)
    os.close(terminal)
    output = os.read(reader, 65536).decode()
    os.close(reader)
    assert "\r42%\r\nBackup complete" in output

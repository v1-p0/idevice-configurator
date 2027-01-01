# ABOUTME: End-to-end tests of the care for backups: kept versions, the schedule and the file list.
# ABOUTME: A fake systemctl on PATH records the calls, because the tests must not change the user's own services.
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
from backup_factory import app_files, create_backup
from commands import COMMAND, run
from programs import install_program
from simulator import SimulatedIPhone
from system import LINK_TO_ITSELF, is_private


def test_older_versions_of_a_backup_are_kept_up_to_the_limit(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    create_backup(iphone.backup_source, [])
    folder = tmp_path / "backups"
    unrelated = folder / f"{iphone.udid} my notes"
    unrelated.mkdir(parents=True)
    for version in ("2020-01-01 000000", "2021-01-01 000000"):
        create_backup(folder / f"{iphone.udid} {version}", [])
    result = run("backup", "create", folder, "--keep", "2")
    assert "Kept" in result.stderr
    names = sorted(path.name for path in folder.iterdir())
    assert f"{iphone.udid} 2020-01-01 000000" not in names
    assert f"{iphone.udid} 2021-01-01 000000" in names
    assert unrelated.is_dir()
    listed = json.loads(run("--json", "backup", "list", folder).stdout)
    assert len(listed) == 3  # the backup itself and two versions


def test_a_failed_copy_leaves_no_partial_folder(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    create_backup(iphone.backup_source, [])
    folder = tmp_path / "backups"
    (folder / iphone.udid).mkdir(parents=True)
    (folder / iphone.udid / "broken").symlink_to("broken")
    assert LINK_TO_ITSELF in run("backup", "create", folder, "--keep", "2", code=1).stderr
    assert [path.name for path in folder.iterdir()] == [iphone.udid]


def test_a_locked_device_is_described_in_words(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    create_backup(iphone.backup_source, [])
    iphone.locked = True
    error = run("backup", "create", tmp_path / "backups", code=1).stderr
    assert "The device is locked. Unlock it and enter its passcode" in error
    assert "ErrorCode" not in error
    assert "pymobiledevice3" not in error


def test_info_refuses_a_folder_that_is_not_a_backup(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "backups/phone", [])
    (backup.parent / "loop").symlink_to("loop")  # the files of another folder are not counted
    error = run("backup", "info", backup.parent, code=1).stderr
    assert "is not an iOS backup" in error
    assert "DIRECTORY/UDID" in error
    assert "not a folder" in run("backup", "info", tmp_path / "missing", code=1).stderr


def test_info_describes_a_backup_that_was_interrupted(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "phone", [])
    (backup / "Manifest.plist").unlink()
    assert "Files on this computer" in run("backup", "info", backup).stdout


def test_keep_refuses_a_number_below_one(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    del iphone
    assert "at least 1" in run("backup", "create", tmp_path / "b", "--keep", "0", code=2).stderr


@pytest.fixture
def systemctl(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    del home
    folder, calls = tmp_path / "bin", tmp_path / "calls"
    folder.mkdir()
    script = folder / "systemctl"
    install_program(script, f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return calls


def test_automatic_backups_are_switched_on_and_off(systemctl: Path, home: Path, tmp_path: Path) -> None:
    folder = tmp_path / 'my "100%" $HOME backups'
    run("--udid", "00008110-AAAA", "backup", "schedule", folder, "--every", "daily", "--keep", "3")
    units = home / ".config/systemd/user"
    service = (units / "idevice-configurator-backup.service").read_text(encoding="utf-8")
    timer = (units / "idevice-configurator-backup.timer").read_text(encoding="utf-8")
    assert "OnCalendar=daily" in timer
    assert "Persistent=true" in timer
    assert '"--udid" "00008110-AAAA" "backup" "create"' in service
    assert 'my \\"100%%\\" $$HOME backups' in service
    assert str(COMMAND).replace("\\", "\\\\") in service
    assert "--user enable --now idevice-configurator-backup.timer" in systemctl.read_text(encoding="utf-8")
    if shutil.which("systemd-analyze"):
        checked = subprocess.run(
            ["systemd-analyze", "--user", "verify", str(units / "idevice-configurator-backup.timer")],  # noqa: S607
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        assert "idevice-configurator" not in checked.stderr, checked.stderr

    run("backup", "unschedule")
    assert "--user disable --now idevice-configurator-backup.timer" in systemctl.read_text(encoding="utf-8")
    assert list(units.iterdir()) == []


@pytest.fixture
def strict_systemctl(systemctl: Path, tmp_path: Path, home: Path) -> Path:
    """Like the real one, it refuses to start a timer with a wrong time."""
    timer = home / ".config/systemd/user/idevice-configurator-backup.timer"
    with (tmp_path / "bin/systemctl").open("a", newline="\n") as script:
        script.write(
            f'case "$*" in *enable*) if grep -q "OnCalendar=sometimes" "{timer}"; then\n'
            'echo "Unit has a bad unit file setting." >&2; exit 1; fi;; esac\n'
        )
    return systemctl


def test_a_wrong_time_switches_nothing_on(strict_systemctl: Path, home: Path, tmp_path: Path) -> None:
    result = run("backup", "schedule", tmp_path, "--every", "sometimes", code=1)
    assert "bad unit file setting" in result.stderr
    assert list((home / ".config/systemd/user").iterdir()) == []
    # `enable` can leave its link behind although the start failed.
    calls = strict_systemctl.read_text(encoding="utf-8").splitlines()
    assert calls[-2:] == ["--user disable --now idevice-configurator-backup.timer", "--user daemon-reload"]
    assert "not switched on" in run("backup", "unschedule", code=1).stderr


def test_a_wrong_time_keeps_the_schedule_that_is_on(strict_systemctl: Path, home: Path, tmp_path: Path) -> None:
    units = home / ".config/systemd/user"
    run("backup", "schedule", tmp_path / "first", "--every", "daily")
    before = {path.name: path.read_text(encoding="utf-8") for path in units.iterdir()}
    run("backup", "schedule", tmp_path / "second", "--every", "sometimes", code=1)
    assert {path.name: path.read_text(encoding="utf-8") for path in units.iterdir()} == before
    calls = strict_systemctl.read_text(encoding="utf-8").splitlines()
    assert calls[-2:] == ["--user daemon-reload", "--user enable --now idevice-configurator-backup.timer"]


def test_a_line_break_in_the_folder_cannot_add_a_service_setting(systemctl: Path, tmp_path: Path) -> None:
    result = run("backup", "schedule", str(tmp_path / "a\nExecStartPre=evil"), "--every", "daily", code=1)
    assert "line break" in result.stderr
    assert not systemctl.exists()


def test_the_command_of_the_timer_makes_a_backup(
    systemctl: Path, iphone: SimulatedIPhone, home: Path, tmp_path: Path
) -> None:
    notifications = tmp_path / "notifications"
    program = systemctl.with_name("bin") / "notify-send"
    install_program(program, f'#!/bin/sh\necho "$@" >> "{notifications}"\n')
    create_backup(iphone.backup_source, [])
    folder = tmp_path / "backups"
    run("--udid", iphone.udid, "backup", "schedule", folder, "--keep", "1")
    service = (home / ".config/systemd/user/idevice-configurator-backup.service").read_text(encoding="utf-8")
    command = next(line.removeprefix("ExecStart=") for line in service.splitlines() if line.startswith("ExecStart="))
    run(*shlex.split(command)[1:])
    assert len(list(folder.iterdir())) == 2  # the backup and one version
    assert "passcode" in notifications.read_text(encoding="utf-8")


def test_files_of_a_backup_are_listed(tmp_path: Path) -> None:
    backup = create_backup(tmp_path / "b", app_files(), "secret")
    lines = run("backup", "files", backup, "--domain", "MediaDomain", stdin="secret\n").stdout.splitlines()
    assert lines == ["MediaDomain\tLibrary/SMS/Attachments/ab/1/dinner.jpg"]
    assert len(run("backup", "files", backup, stdin="secret\n").stdout.splitlines()) == len(app_files())


def test_wifi_profile_takes_the_password_from_the_prompt(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    output = tmp_path / "wifi.mobileconfig"
    run("profile", "wifi", "Home", "--output", output, stdin="wifi-password\n")
    assert is_private(output)
    run("profile", "install", output)
    (payload,) = next(iter(iphone.profiles.values()))["PayloadContent"]
    assert payload["PayloadType"] == "com.apple.wifi.managed"
    assert (payload["SSID_STR"], payload["Password"], payload["EncryptionType"]) == ("Home", "wifi-password", "WPA")


def test_info_shows_the_storage(iphone: SimulatedIPhone) -> None:
    del iphone
    info = json.loads(run("--json", "info").stdout)
    assert info["TotalDataAvailable"] == 64_000_000_000
    assert info["AmountDataAvailable"] == 32_000_000_000
    assert info["MarketingName"] == "iPhone 13"

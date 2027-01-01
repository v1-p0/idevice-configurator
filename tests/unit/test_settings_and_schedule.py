# ABOUTME: Unit tests for the files of the settings and the schedule: unusual names, damaged files and a full disk.
# ABOUTME: A fake systemctl on PATH accepts each call, because the tests must not change the user's own services.
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest
from full_disk import full_disk
from programs import install_program

from idevice_configurator import automatic, schedule
from idevice_configurator.errors import SupervisorError
from idevice_configurator.gui import settings


@pytest.fixture
def units(home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    program = home / "bin/systemctl"
    program.parent.mkdir()
    install_program(program, "#!/bin/sh\n")
    monkeypatch.setenv("PATH", f"{program.parent}{os.pathsep}{os.environ['PATH']}")
    return home / "config/systemd/user"


@pytest.mark.usefixtures("home")
def test_a_folder_with_a_name_that_is_not_utf_8_is_remembered() -> None:
    folder = "/backups/\udcff"
    settings.save(settings.Settings(folder, {}))
    assert settings.load().directory == folder


def test_a_full_disk_keeps_the_earlier_schedule(units: Path) -> None:
    schedule.enable(["backup"], "daily")
    before = {path.name: path.read_bytes() for path in units.iterdir()}
    with full_disk(), pytest.raises(OSError, match="too large"):
        schedule.enable(["backup"], "weekly")
    assert {path.name: path.read_bytes() for path in units.iterdir()} == before


def test_a_damaged_schedule_can_be_replaced(units: Path) -> None:
    schedule.enable(["backup"], "daily")
    for path in units.iterdir():
        path.write_bytes(b"\xff\n")
    assert schedule.current() == ""
    schedule.enable(["backup"], "weekly")
    assert schedule.current() == "weekly"


def test_the_schedule_finds_the_command_if_python_runs_the_module(units: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["/src/idevice_configurator/__main__.py"])
    schedule.enable(["backup"], "daily")
    assert Path(scheduled_command(units)).is_file()


def scheduled_command(units: Path) -> str:
    lines = (units / "idevice-configurator-backup.service").read_text(encoding="utf-8").splitlines()
    return next(line for line in lines if "ExecStart" in line).split('"')[1].replace("\\\\", "\\")


def test_the_schedule_of_an_appimage_runs_the_file_and_not_its_temporary_mount(
    units: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mount, image = tmp_path / "mount", tmp_path / "idevice-configurator.AppImage"
    program = mount / "usr/bin/idevice-configurator"
    program.parent.mkdir(parents=True)
    program.touch()
    monkeypatch.setattr(sys, "argv", [str(program)])
    monkeypatch.setattr(sys, "executable", str(mount / "usr/lib/idevice-configurator/bin/python3"))
    monkeypatch.setenv("APPDIR", str(mount))
    monkeypatch.setenv("APPIMAGE", str(image))
    schedule.enable(["backup"], "daily")
    assert scheduled_command(units) == str(image)


def test_the_schedule_ignores_the_appimage_of_a_terminal_that_started_the_command(
    units: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPDIR", str(tmp_path / "terminal"))
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "terminal.AppImage"))
    schedule.enable(["backup"], "daily")
    assert scheduled_command(units) != str(tmp_path / "terminal.AppImage")


def test_the_schedule_keeps_the_link_that_an_update_changes(
    units: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On NixOS the target of the link has the version in its path, and it goes away after an update.
    store, profile = tmp_path / "store/idevice-configurator-1/bin", tmp_path / "profile/bin"
    store.mkdir(parents=True)
    profile.mkdir(parents=True)
    suffix = ".exe" if sys.platform == "win32" else ""
    for name in (f"idevice-configurator{suffix}", "idevice-configurator-gui"):
        (store / name).touch()
        (profile / name).symlink_to(store / name)
    monkeypatch.setattr(sys, "argv", [str(profile / "idevice-configurator-gui")])
    schedule.enable(["backup"], "daily")
    assert scheduled_command(units) == str(profile / f"idevice-configurator{suffix}")


def test_a_schedule_with_a_name_that_systemd_cannot_read_is_refused(units: Path) -> None:
    with pytest.raises(SupervisorError, match="UTF-8"):
        schedule.enable(["backup", "create", "/backups/\udce8"], "daily")
    assert not units.exists()


@pytest.mark.parametrize(
    ("kind", "every"),
    [("", ""), ("hourly", "hourly"), ("daily", "*-*-* 07:00:00"), ("weekly", "Mon *-*-* 07:00:00")],
)
def test_a_kind_and_a_time_make_a_schedule_and_come_back(kind: str, every: str) -> None:
    assert schedule.calendar(kind, "07:00") == every
    assert schedule.parts(every) == (kind, "07:00" if ":" in every else "")


def test_a_schedule_from_a_terminal_is_recognized() -> None:
    assert schedule.parts("daily") == ("daily", "00:00")
    assert schedule.parts("weekly") == ("weekly", "00:00")
    assert schedule.parts("Fri *-*-* 07:30:00") == ("Fri *-*-* 07:30:00", "")


def test_the_state_of_the_timer_comes_from_systemd(units: Path) -> None:
    assert schedule.state() == {}  # no schedule, so no question to systemd
    schedule.enable(["backup"], "daily")
    install_program(
        units.parents[2] / "bin/systemctl",
        '#!/bin/sh\ncase "$*" in *show*timer*) echo NextElapseUSecRealtime=Tue 20:00; echo LastTriggerUSec=;;\n'
        "*show*) echo SubState=dead; echo NRestarts=0;; esac\n",
    )
    assert schedule.state() == {
        "Timer": "idevice-configurator-backup.timer",
        "Next start": "Tue 20:00",
        "Backup service": "not running",
        "Tries after a problem": "0",
    }


def test_a_failed_backup_is_tried_again_until_the_schedule_is_off(units: Path) -> None:
    install_program(units.parents[2] / "bin/systemctl", f'#!/bin/sh\necho "$@" >> "{units.parents[2]}/calls"\n')
    schedule.enable(["backup"], "daily")
    lines = (units / "idevice-configurator-backup.service").read_text(encoding="utf-8").splitlines()
    assert {"Restart=on-failure", "RestartSec=15min", "StartLimitIntervalSec=0"} <= set(lines)
    now = datetime.now().astimezone()
    automatic.save(automatic.Result(now, now, "No device answers.", now))
    schedule.disable()
    # Without this, systemd starts the next try although the timer is off.
    assert "--user stop idevice-configurator-backup.service" in (units.parents[2] / "calls").read_text(encoding="utf-8")
    assert automatic.last() is None


def test_a_result_from_before_the_passcode_notification_was_saved_separately_loads(home: Path) -> None:
    now = datetime.now().astimezone()
    file = home / "state/idevice-configurator/automatic-backup.json"
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"started": now.isoformat(), "notified": now.isoformat(), "problem": "No answer."}))
    assert automatic.last() == automatic.Result(now, None, "No answer.", now, None)

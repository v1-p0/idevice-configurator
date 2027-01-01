# ABOUTME: End-to-end tests of the device tools: battery, power, name, log, crash reports, app documents, home screen.
# ABOUTME: They run the installed command against the simulated iPhone.
import json
import subprocess
from pathlib import Path

import pytest
from commands import COMMAND, run
from simulator import SimulatedIPhone
from system import INTERRUPTIBLE, press_control_c


def test_battery_reports_level_and_health(iphone: SimulatedIPhone) -> None:
    del iphone
    battery = json.loads(run("--json", "battery").stdout)
    assert battery["level_percent"] == 81
    assert battery["health_percent"] == 90
    assert battery["cycle_count"] == 312
    assert battery["temperature_celsius"] == 29.5
    assert battery["charger_watts"] == 15


def test_power_and_name(iphone: SimulatedIPhone) -> None:
    for command in ("restart", "shutdown", "sleep"):
        run(command)
    assert iphone.power_requests == ["Restart", "Shutdown", "Sleep"]
    run("rename", "Kitchen iPad")
    assert iphone.values["DeviceName"] == "Kitchen iPad"
    assert "empty" in run("rename", " ", code=1).stderr


def test_the_log_is_filtered_and_ends_without_an_error(iphone: SimulatedIPhone) -> None:
    del iphone
    process = subprocess.Popen(
        [str(COMMAND), "log", "--match", "SpringBoard"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        **INTERRUPTIBLE,
    )
    assert process.stdout is not None
    assert process.stdout.readline() == "SpringBoard: second line\n"
    press_control_c(process)
    output, errors = process.communicate(timeout=20)
    assert (output, errors, process.returncode) == ("", "", 130)


def test_crash_reports_are_copied_and_stay_on_the_device(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    (iphone.crashes / "App.ips").write_text("report")
    run("crashes", "pull", tmp_path / "out")
    assert {path.name for path in (tmp_path / "out").rglob("*.ips")} == {"App.ips", "pending.ips"}
    assert (iphone.crashes / "App.ips").exists()


def test_documents_of_an_app(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    app = ("--app", "com.example.notes")
    note = tmp_path / "note.txt"
    note.write_text("hi")
    run("files", "push", note, "/Documents/note.txt", *app)
    assert (iphone.containers / "com.example.notes/Documents/note.txt").read_text(encoding="utf-8") == "hi"
    assert "note.txt" in run("files", "ls", "/Documents", *app).stdout
    run("files", "pull", "/Documents/note.txt", tmp_path / "copy.txt", *app)
    assert (tmp_path / "copy.txt").read_text(encoding="utf-8") == "hi"
    for path in ("/", "/Documents", "Documents/"):
        assert "whole" in run("files", "rm", path, *app, code=1).stderr
    run("files", "rm", "/Documents/note.txt", *app)
    assert "No app" in run("files", "ls", "--app", "com.example.missing", code=1).stderr


def test_the_home_screen_layout_is_saved_and_restored(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    before = iphone.home_screen
    layout = tmp_path / "layout.plist"
    run("home-screen", "save", layout)
    iphone.home_screen = []
    run("home-screen", "restore", layout)
    assert iphone.home_screen == before


@pytest.mark.parametrize("content", [b"not a plist", b'<plist version="1.0"><dict/></plist>'])
def test_a_wrong_layout_file_is_refused(iphone: SimulatedIPhone, tmp_path: Path, content: bytes) -> None:
    before = iphone.home_screen
    layout = tmp_path / "layout.plist"
    layout.write_bytes(content)
    assert "layout" in run("home-screen", "restore", layout, code=1).stderr
    assert iphone.home_screen == before

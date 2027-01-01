# ABOUTME: Runs the commands that move a backup to a new device and that update iOS, with the simulated iPhone.
# ABOUTME: They run in this process, because the addresses of Apple and the program that installs need stand-ins.
import json
import signal
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from backup_factory import create_backup
from commands import install_fake_ipatool, run
from firmware_server import CONTENT, FirmwareServer
from simulator import SimulatedIPhone

from idevice_configurator import cli, ios_update

OLD = "00008110-000000000000AAAA"


# Move


def test_a_backup_is_checked_and_restored_to_a_new_device(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    backup = create_backup(tmp_path / OLD, [], "secret")
    assert "passes the checks" in run("move", "check", backup).stderr
    wrong = run("move", "restore", backup, "--confirm", "OTHER", stdin="secret\n", code=1)
    assert "--confirm" in wrong.stderr
    assert iphone.restored_manifest == b""
    result = run("move", "restore", backup, "--confirm", iphone.udid, stdin="secret\n")
    assert "Experimental" in result.stderr
    assert iphone.restored_manifest == (backup / "Manifest.plist").read_bytes()


def test_a_failed_check_changes_nothing(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    iphone.find_my = True
    backup = create_backup(tmp_path / OLD, [])
    result = run("--json", "move", "check", backup, code=1)
    assert "failed" in [check["state"] for check in json.loads(result.stdout)]
    assert "Nothing was changed" in run("move", "restore", backup, "--confirm", iphone.udid, code=1).stderr
    assert iphone.restored_manifest == b""


# Update


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Iterator[FirmwareServer]:
    server = FirmwareServer()
    monkeypatch.setattr(ios_update, "CATALOG", server.address + "/v4/device/{}")
    monkeypatch.setattr(ios_update, "DOWNLOADS", server.address + "/")
    monkeypatch.setattr(ios_update, "recovery_allowed", lambda: True)
    yield server
    server.close()


@pytest.fixture
def folder(tmp_path: Path, iphone: SimulatedIPhone) -> Path:
    now = datetime.now(UTC).replace(tzinfo=None)
    create_backup(tmp_path / "backups" / iphone.udid, [], info={"Last Backup Date": now})
    return tmp_path / "backups"


@pytest.fixture
def signals() -> Iterator[None]:
    """The command ignores the signals that would end it. The tests need them again."""
    numbers = [signal.SIGINT, signal.SIGTERM]
    if sys.platform != "win32":
        numbers.append(signal.SIGHUP)
    before = {number: signal.getsignal(number) for number in numbers}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


def worker(monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    monkeypatch.setattr(ios_update, "WORKER", [sys.executable, "-c", "import json, pathlib, sys\n" + script])


@pytest.mark.usefixtures("signals")
def test_ios_is_checked_downloaded_and_installed(
    iphone: SimulatedIPhone,
    web: FirmwareServer,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install = ["update", "install", str(folder), "--confirm", iphone.udid]
    web.offer("18.6")
    assert cli.main(["update", "check", str(folder)]) == 0
    output, errors = capsys.readouterr()
    assert "iOS 18.6 (B18.6)" in errors
    assert "not downloaded" in errors
    assert "connected by USB" in output
    assert cli.main(install) == 1
    assert "Download iOS 18.6 first" in capsys.readouterr().err
    assert cli.main(["update", "download"]) == 0
    file = ios_update.cache() / "18.6.ipsw"
    assert file.read_bytes() == CONTENT
    capsys.readouterr()

    asked = folder / "arguments"
    script = f"pathlib.Path({str(asked)!r}).write_text(json.dumps(sys.argv[1:]))\n"
    worker(monkeypatch, script + "print(json.dumps({'installing': True, 'stage': 'Installing iOS.', 'percent': 40}))")
    assert cli.main([*install[:-1], "OTHER"]) == 1
    assert not asked.exists()
    assert cli.main(install) == 0
    errors = capsys.readouterr().err
    assert "Experimental" in errors
    assert "Installing iOS." in errors
    assert "40%" in errors
    assert "The update is complete" in errors
    assert json.loads(asked.read_text(encoding="utf-8")) == ["install", iphone.udid, str(file)]
    assert not file.exists()
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_IGN
    if sys.platform != "win32":
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN


@pytest.mark.usefixtures("web")
def test_the_newest_ios_needs_no_update(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["update", "check", str(folder)]) == 0
    assert "already has the newest iOS" in capsys.readouterr().err
    assert cli.main(["update", "download"]) == 0
    assert "already has the newest iOS" in capsys.readouterr().err


def test_a_device_without_a_backup_does_not_pass(
    iphone: SimulatedIPhone, web: FirmwareServer, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    web.offer("18.6")
    assert cli.main(["update", "check", str(tmp_path)]) == 1
    output, errors = capsys.readouterr()
    assert "Make a backup first" in output
    assert "did not pass" in errors
    assert cli.main(["update", "install", str(tmp_path), "--confirm", iphone.udid]) == 1
    assert "Nothing was changed" in capsys.readouterr().err


@pytest.mark.usefixtures("home")
def test_the_recovery_mode_ends(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    worker(monkeypatch, "assert sys.argv[1:] == ['leave']")
    assert cli.main(["update", "leave-recovery"]) == 0
    assert "leaves the recovery mode" in capsys.readouterr().err


# The App Store


def test_an_app_from_the_store_is_installed(
    iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = install_fake_ipatool(tmp_path / "bin", monkeypatch)
    before = len(iphone.apps)
    run("store", "install", "com.example.free", "--purchase")
    assert "--purchase" in calls.read_text(encoding="utf-8")
    assert len(iphone.apps) == before + 1

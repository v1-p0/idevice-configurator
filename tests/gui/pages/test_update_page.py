# ABOUTME: Drives the experimental update of iOS in the real window, up to a stand-in for the installation.
# ABOUTME: The simulated iPhone has no recovery mode, so these tests cannot prove that a real update works.
import hashlib
import json
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from backup_factory import create_backup
from driver import Driver, wait_until
from firmware_server import CONTENT, FirmwareServer
from simulator import SimulatedIPhone

from idevice_configurator import ios_update
from idevice_configurator.gui.window import Window


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Iterator[FirmwareServer]:
    server = FirmwareServer()
    monkeypatch.setattr(ios_update, "CATALOG", server.address + "/v4/device/{}")
    monkeypatch.setattr(ios_update, "DOWNLOADS", server.address + "/")
    monkeypatch.setattr(ios_update, "recovery_allowed", lambda: True)
    yield server
    server.close()


@pytest.fixture
def cached(home: Path) -> Path:
    return home / "cache/idevice-configurator/18.6.ipsw"


def back_up(home: Path, iphone: SimulatedIPhone) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    info: dict[str, object] = {"Device Name": "Test iPhone", "Last Backup Date": now}
    create_backup(home / "iPhone Backups" / iphone.udid, [], info=info)


def worker(monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    monkeypatch.setattr(ios_update, "WORKER", [sys.executable, "-c", "import json, pathlib, sys, time\n" + script])


def install(driver: Driver) -> None:
    driver.click("installUpdate")
    assert not driver.item("typedConfirmationAccept").property("enabled")
    driver.fill("typedName", "Test iPhone")
    driver.click("typedConfirmationAccept")


def look(driver: Driver) -> None:
    driver.open("Update")
    driver.click("lookForUpdate")
    driver.wait_idle()


def test_an_update_is_downloaded_and_installed(
    driver: Driver,
    window: Window,
    iphone: SimulatedIPhone,
    web: FirmwareServer,
    home: Path,
    cached: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    back_up(home, iphone)
    web.offer("18.6")
    go = home / "go"
    worker(
        monkeypatch,
        f"pathlib.Path({str(home / 'arguments')!r}).write_text(json.dumps(sys.argv[1:]))\n"
        "print(json.dumps({'installing': True, 'stage': 'Installing iOS.', 'percent': 40}), flush=True)\n"
        f"while not pathlib.Path({str(go)!r}).exists(): time.sleep(0.01)",
    )
    look(driver)
    assert "never tested" in driver.item("updateNote").property("text")
    assert "iOS 18.6 (B18.6)" in driver.text("updateOffer")
    assert not driver.item("installUpdate").property("enabled")
    driver.click("downloadUpdate")
    wait_until(lambda: "Download complete" in driver.text("message"), "the download")
    assert hashlib.sha256(cached.read_bytes()).digest() == hashlib.sha256(CONTENT).digest()
    install(driver)
    wait_until(lambda: driver.text("message") == "Installing iOS.", "the installation")
    driver.root.close()
    wait_until(lambda: "closes only after" in driver.text("message"), "the refusal to close")
    assert driver.root.isVisible()
    go.touch()
    wait_until(lambda: "The update is complete" in driver.text("message"), "the end")
    assert json.loads((home / "arguments").read_text(encoding="utf-8")) == ["install", iphone.udid, str(cached)]
    assert not cached.exists()
    assert not window.update.property("installing")


def test_a_failed_check_keeps_the_installation_off(
    driver: Driver, window: Window, web: FirmwareServer, cached: Path
) -> None:
    web.offer("18.6")
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(CONTENT)
    look(driver)
    assert any("no backup of this device" in check["text"] for check in window.update.property("checks"))
    assert not driver.item("installUpdate").property("enabled")


def test_a_failed_installation_says_how_to_leave_recovery_mode(
    driver: Driver,
    window: Window,
    iphone: SimulatedIPhone,
    web: FirmwareServer,
    home: Path,
    cached: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    back_up(home, iphone)
    web.offer("18.6")
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(CONTENT)
    worker(monkeypatch, "print(json.dumps({'error': 'It failed. ' + 'Leave recovery mode'})); sys.exit(1)")
    look(driver)
    install(driver)
    wait_until(lambda: "It failed." in driver.text("message"), "the error")
    assert cached.exists()
    assert not window.update.property("installing")
    worker(monkeypatch, "assert sys.argv[1:] == ['leave']")
    driver.click("leaveRecovery")
    wait_until(lambda: "leaves the recovery mode" in driver.text("message"), "the restart")


def test_the_newest_ios_has_no_offer(driver: Driver, web: FirmwareServer) -> None:
    web.offer("18.5")
    look(driver)
    assert "already has the newest iOS" in driver.text("message")
    assert not driver.item("downloadUpdate").isVisible()

# ABOUTME: Drives the real desktop window with mouse clicks, against the simulated iPhone.
# ABOUTME: Qt draws off screen, so the tests need no display.
import asyncio
import json
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from backup_factory import BackupFile, create_backup, sms_database
from driver import Driver, shows, visible_texts, wait_until
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from session_bus import session_bus
from shiboken6 import isValid
from simulator import SimulatedIPhone, SimulatedUsbmuxd
from system import FILE_EXISTS, NO_USBMUXD, is_private

from idevice_configurator.gui.window import Window

COMMAND = Path(sys.executable).parent / "idevice-configurator-gui"


def test_the_attached_device_is_shown_with_its_supervision(iphone: SimulatedIPhone, driver: Driver) -> None:
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    assert "18.5" in driver.text("deviceDetails")
    assert driver.text("supervision") == "Not supervised"
    iphone.cloud_configuration = {"IsSupervised": True, "OrganizationName": "Example Org"}
    driver.click("refresh")
    wait_until(lambda: driver.text("supervision") == "Supervised by Example Org", "the new status")


@pytest.mark.usefixtures("application")
def test_a_notice_from_the_start_stays_until_the_user_closes_it(iphone: SimulatedIPhone) -> None:
    del iphone
    window = Window(["First notice.", "Second notice."])
    try:
        driver = Driver(window)
        wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
        driver.wait_idle()
        shown = shows(driver, "First notice.\n\nSecond notice.")
        assert shown()
        driver.click("startNoticeAccept")
        wait_until(lambda: not shown(), "the end of the dialog")
    finally:
        window.close()


def test_a_backup_reports_its_progress_and_location(iphone: SimulatedIPhone, driver: Driver, home: Path) -> None:
    create_backup(iphone.backup_source, [])
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    assert "not encrypted" in driver.text("encryption")
    driver.open("Backup")
    driver.click("backUp")
    wait_until(lambda: "Backup complete" in driver.text("message"), "the backup")
    assert driver.item("progress").property("value") == 42
    assert (home / "iPhone Backups" / iphone.udid / "Manifest.db").is_file()


def test_without_a_device_the_window_says_so_and_recovers(
    driver: Driver, usbmuxd: SimulatedUsbmuxd, tmp_path: Path
) -> None:
    wait_until(lambda: "No device" in driver.text("deviceDetails"), "the empty state")
    assert not driver.item("backUp").property("enabled")
    usbmuxd.devices.append(SimulatedIPhone(tmp_path))
    driver.click("refresh")
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")


def test_markup_in_a_device_name_is_shown_as_plain_text(iphone: SimulatedIPhone, driver: Driver) -> None:
    name = "<img src='http://example.com/x.png'>"
    iphone.values["DeviceName"] = name
    driver.click("refresh")
    wait_until(lambda: driver.text("deviceName") == name, "the device")
    # The heading and the entry in the device list. Qt crashes here if either one reads HTML.
    assert list(visible_texts(driver.root.contentItem())).count(name) == 2


def test_an_error_is_shown_in_the_window(iphone: SimulatedIPhone, driver: Driver, home: Path) -> None:
    del iphone
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    (home / "iPhone Backups").write_text("a file is in the way")
    driver.open("Backup")
    driver.click("backUp")
    wait_until(lambda: FILE_EXISTS in driver.text("message"), "the error")
    assert driver.item("backUp").property("enabled")


def test_devices_appear_and_disappear_without_a_click(
    driver: Driver, usbmuxd: SimulatedUsbmuxd, tmp_path: Path
) -> None:
    wait_until(lambda: "No device" in driver.text("deviceDetails"), "the empty state")
    usbmuxd.devices.append(SimulatedIPhone(tmp_path))
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    usbmuxd.devices.clear()
    wait_until(lambda: "No device" in driver.text("deviceDetails"), "the empty state")
    assert driver.text("deviceName") == ""


def test_attaching_a_second_device_keeps_the_selected_one(
    iphone: SimulatedIPhone, driver: Driver, usbmuxd: SimulatedUsbmuxd, tmp_path_factory: pytest.TempPathFactory
) -> None:
    del iphone
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    second = SimulatedIPhone(tmp_path_factory.mktemp("second"), udid="00008110-0000000000000002")
    second.values["DeviceName"] = "Second"
    usbmuxd.devices.insert(0, second)
    wait_until(lambda: f"…{second.udid[-10:]}" in visible_texts(driver.root.contentItem()), "the second device")
    assert driver.text("deviceName") == "Test iPhone"


def test_a_running_backup_can_be_cancelled(iphone: SimulatedIPhone, driver: Driver) -> None:
    create_backup(iphone.backup_source, [])
    iphone.hold_backup = True
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    assert not driver.item("cancel").property("visible")
    driver.open("Backup")
    driver.click("backUp")
    wait_until(lambda: driver.item("progress").property("value") == 42, "the progress")
    driver.click("cancel")
    wait_until(lambda: "Backup cancelled" in driver.text("message"), "the cancellation")
    wait_until(lambda: iphone.backup_disconnected, "the device to be released")
    assert driver.item("backUp").property("enabled")


def saved_backup(home: Path, password: str = "") -> Path:
    files = [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())]
    return create_backup(home / "iPhone Backups" / "00008110-000A1B2C3D4E5F60", files, password)


def exported(home: Path) -> list[Path]:
    return list((home / "iPhone Exports").glob("*messages*"))


def test_messages_are_exported_from_a_backup_without_a_device(
    home: Path, usbmuxd: SimulatedUsbmuxd, application: QGuiApplication
) -> None:
    del usbmuxd, application
    saved_backup(home)
    window = Window()
    try:
        driver = Driver(window)
        driver.open("Data")
        driver.item("format").setProperty("currentIndex", 3)
        assert driver.item("format").property("currentText") == "Data (JSON)"
        driver.click("export")
        wait_until(lambda: "Exported 3 records" in driver.text("message"), "the export")
    finally:
        window.close()
    (output,) = exported(home)
    assert output.suffix == ".jsonl"
    assert json.loads(output.read_text(encoding="utf-8").splitlines()[0])["text"] == "Hello"
    assert is_private(output)


def test_an_encrypted_backup_asks_for_its_password(
    home: Path, usbmuxd: SimulatedUsbmuxd, application: QGuiApplication
) -> None:
    del usbmuxd, application
    saved_backup(home, "secret")
    window = Window()
    try:
        driver = Driver(window)
        for password, message in (("wrong", "does not unlock"), ("secret", "Exported 3 records")):
            driver.open("Data")
            wait_until(lambda: not driver.item("passwordDialogField").isVisible(), "the previous dialog to close")
            driver.click("export")
            field = driver.item("passwordDialogField")
            wait_until(lambda field=field: bool(field.property("activeFocus")), "the password field")
            assert field.property("text") == ""
            for character in password:
                QTest.keyClick(driver.root, Qt.Key(ord(character.upper())))
            QTest.keyClick(driver.root, Qt.Key.Key_Return)
            wait_until(lambda message=message: message in driver.text("message"), message)
    finally:
        window.close()
    assert len(exported(home)) == 1


def test_a_new_backup_can_be_exported_and_its_result_stays_after_the_device_is_removed(
    iphone: SimulatedIPhone, driver: Driver, usbmuxd: SimulatedUsbmuxd
) -> None:
    create_backup(iphone.backup_source, [])
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    assert not driver.item("export").property("enabled")
    driver.open("Backup")
    driver.click("backUp")
    wait_until(lambda: bool(driver.item("export").property("enabled")), "the saved backup")
    usbmuxd.devices.clear()
    wait_until(lambda: "No device" in driver.text("deviceDetails"), "the empty state")
    assert "Backup complete" in driver.text("message")


def test_the_window_reports_that_usbmuxd_stopped(
    iphone: SimulatedIPhone, driver: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    del iphone
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    monkeypatch.setenv("USBMUXD_SOCKET_ADDRESS", NO_USBMUXD)
    wait_until(lambda: "Cannot reach" in driver.text("message"), "the error")
    assert driver.text("deviceName") == ""


def test_the_chosen_backup_is_exported_and_its_name_is_plain_text(home: Path, driver: Driver) -> None:
    folder = home / "iPhone Backups"
    create_backup(folder / "first", [])
    second = create_backup(folder / "second", [BackupFile("HomeDomain", "Library/SMS/sms.db", sms_database())])
    name = "<img src='http://example.com/x.png'>"
    (second / "Info.plist").write_bytes(plistlib.dumps({"Device Name": name}))
    driver.click("refresh")
    driver.open("Data")
    wait_until(lambda: driver.item("savedBackups").property("count") == 2, "the backups")
    wait_until(lambda: bool(driver.item("savedBackups").property("enabled")), "the backup menu")
    driver.item("savedBackups").forceActiveFocus()
    QTest.keyClick(driver.root, Qt.Key.Key_Down)
    wait_until(lambda: f"{name} (second)" in visible_texts(driver.root.contentItem()), "the second backup")
    driver.click("export")
    wait_until(lambda: "Exported 3 records" in driver.text("message"), "the export")
    assert exported(home)[0].name.startswith("second messages ")


def test_a_backup_with_an_unknown_database_format_is_reported(home: Path, driver: Driver) -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE other (id)")
    data = connection.serialize()
    connection.close()
    create_backup(home / "iPhone Backups" / "future", [BackupFile("HomeDomain", "Library/SMS/sms.db", data)])
    driver.click("refresh")
    driver.open("Data")
    driver.click("export")
    wait_until(lambda: "no such table" in driver.text("message"), "the error")
    assert exported(home) == []


@pytest.fixture
def bus_without_portal(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A session as on a server or a small window manager: programs answer on the bus, but no desktop."""
    if sys.platform != "linux":
        yield
        return
    with (
        tempfile.TemporaryDirectory(prefix="bus-") as folder,
        session_bus(Path(folder), portal=False) as address,
    ):
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
        yield


@pytest.mark.usefixtures("iphone", "bus_without_portal")
def test_the_installed_command_starts_and_reads_the_device(usbmuxd: SimulatedUsbmuxd) -> None:
    process = subprocess.Popen([str(COMMAND)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
    try:
        deadline = time.monotonic() + 30
        while "Connect" not in usbmuxd.requests and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        process.terminate()
        output, errors = process.communicate(timeout=10)
    assert "Connect" in usbmuxd.requests, errors
    assert (output, errors) == ("", "")


def test_the_icon_is_set_again_when_the_window_answers(window: Window) -> None:
    """Windows asks for the icon while the window still loads, gets no answer, and shows a general one."""

    class Watcher(QObject):
        changes = 0

        def eventFilter(self, watched: QObject, event: QEvent) -> bool:
            self.changes += event.type() == QEvent.Type.WindowIconChange
            return super().eventFilter(watched, event)

    watcher = Watcher()
    window.root.installEventFilter(watcher)
    wait_until(lambda: watcher.changes > 0, "the icon")
    window.root.removeEventFilter(watcher)


def test_a_second_action_does_not_start_while_one_runs(driver: Driver, window: Window) -> None:
    driver.wait_idle()
    finished: list[str] = []

    async def work(name: str) -> str:
        await asyncio.sleep(0.1)
        return name

    window.controller.start("First.", work("first"), finished.append)
    window.controller.start("Second.", work("second"), finished.append)
    assert driver.text("message") == "First."
    driver.wait_idle()
    assert finished == ["first"]


def test_the_tests_draw_off_screen(application: QGuiApplication) -> None:
    """The settings of the desktop must not open real windows during the tests."""
    del application
    assert QGuiApplication.platformName() == "offscreen"


def test_a_closed_window_leaves_no_qt_object_to_the_garbage_collector(
    application: QGuiApplication, usbmuxd: SimulatedUsbmuxd
) -> None:
    del application, usbmuxd
    window = Window()
    owned = [value for value in vars(window).values() if isinstance(value, QObject)]
    owned += [child for item in owned for child in item.children()]
    window.close()
    assert [item for item in owned if isValid(item)] == []

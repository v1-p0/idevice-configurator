# ABOUTME: Drives the switch for the technical information, its live panel and the list with all details.
# ABOUTME: Private values must stay hidden, and must not reach the clipboard without a choice of the user.
import hashlib
import os
import plistlib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from backup_factory import BackupFile, create_backup, sms_database
from driver import Driver, shows, wait_until
from firmware_server import CONTENT, FirmwareServer
from programs import install_program
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication
from simulator import SimulatedIPhone, SimulatedUsbmuxd

from idevice_configurator import awake, blueprints, ios_update, profiles
from idevice_configurator.gui import nerd_stats, settings
from idevice_configurator.gui.window import Window


@pytest.fixture
def nerd(driver: Driver, iphone: SimulatedIPhone) -> Driver:
    """The window with the panel, and a device that is read."""
    iphone.values |= {"HardwareModel": "D17AP", "PasswordProtected": True, "FromTheNextIOS": "surprise"}
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    driver.wait_idle()
    driver.click("nerdStats")
    return driver


def open_details(driver: Driver, window: Window) -> None:
    driver.click("allDetails")
    wait_until(lambda: not window.nerd.property("loading"), "the details")


def test_the_panel_is_off_at_first_and_is_remembered(driver: Driver, window: Window) -> None:
    assert not driver.item("nerdPanel").isVisible()
    driver.click("nerdStats")
    wait_until(lambda: driver.item("nerdPanel").isVisible(), "the panel")
    assert settings.load().nerd_stats is True
    driver.click("nerdStats")
    wait_until(lambda: not driver.item("nerdPanel").isVisible(), "the end of the panel")
    assert settings.load().nerd_stats is False
    assert not window.nerd.property("running")


def test_the_panel_shows_the_connection(nerd: Driver, usbmuxd: SimulatedUsbmuxd) -> None:
    wait_until(lambda: " ms" in nerd.text("nerdConnection"), "the response time")
    text = nerd.text("nerdConnection")
    assert text.startswith("Cable")
    assert "0 lost" in text
    attached = usbmuxd.devices.copy()
    usbmuxd.devices.clear()
    wait_until(lambda: nerd.text("nerdConnection") == "Not connected", "the removal")
    usbmuxd.devices.extend(attached)
    wait_until(lambda: "1 lost" in nerd.text("nerdConnection"), "the lost connection")


def test_the_panel_shows_the_running_work(nerd: Driver, window: Window, iphone: SimulatedIPhone) -> None:
    assert nerd.text("nerdWork") == "No running work"
    iphone.backup_source.mkdir()
    (iphone.backup_source / "Manifest.db").write_bytes(bytes(3_000_000))
    iphone.hold_backup = True
    window.controller.backUp(0)
    wait_until(lambda: "3.0 MB" in nerd.text("nerdWork"), "the amount")
    wait_until(lambda: "0:01" in nerd.text("nerdWork"), "the time")
    assert "MB/s" in nerd.text("nerdWork")
    window.controller.cancel()
    nerd.wait_idle()
    wait_until(lambda: nerd.text("nerdWork") == "No running work", "the end")


def test_the_list_has_values_of_the_device_and_the_app(nerd: Driver, window: Window) -> None:
    open_details(nerd, window)
    for heading in ("Connection", "Device"):
        assert nerd.item(f"group-{heading}").isVisible()
    found = {row["key"]: row for row in window.nerd.property("details")}
    assert found["HardwareModel"]["value"] == "D17AP"
    assert found["PasswordProtected"]["value"] == "Yes"
    assert found["TotalDataAvailable"]["value"] == "64.0 GB (64000000000)"
    assert found["CycleCount"]["value"] == "312"
    assert found["FromTheNextIOS"]["private"]
    groups = [row["group"] for row in window.nerd.property("details")]
    assert list(dict.fromkeys(groups)) == [
        *("Connection", "Device", "Radio", "Battery", "Storage", "Security", "App", "Recent actions")
    ]
    assert any(row["value"].startswith("Looking for devices.") for row in window.nerd.property("details"))


def test_private_values_are_hidden_until_a_click(nerd: Driver, window: Window) -> None:
    open_details(nerd, window)
    nerd.fill("detailSearch", "SerialNumber")
    # The page Overview behind the dialog shows the serial number too, so read only the list.
    wait_until(lambda: nerd.text("value-SerialNumber") == "Hidden. Click to show.", "the hidden value")
    nerd.click("value-SerialNumber")
    wait_until(lambda: nerd.text("value-SerialNumber") == "TESTSERIAL", "the value")


def test_a_search_does_not_tell_that_a_hidden_value_matches(nerd: Driver, window: Window) -> None:
    open_details(nerd, window)
    nerd.fill("detailSearch", "TESTSERIAL")
    wait_until(shows(nerd, "Nothing matches."), "the empty list")
    nerd.fill("detailSearch", "d17")
    wait_until(shows(nerd, "Board"), "the match")


def test_private_values_are_copied_only_if_the_user_wants_that(nerd: Driver, window: Window) -> None:
    open_details(nerd, window)
    clipboard = QGuiApplication.clipboard()
    nerd.click("copyDetails")
    wait_until(lambda: "D17AP" in clipboard.text(), "the copy")
    for private in ("TESTSERIAL", "Test iPhone", "surprise", "00:00:00:00:00:00", str(window.controller.udid)):
        assert private not in clipboard.text()
    nerd.click("copyPrivate")
    nerd.click("copyDetails")
    wait_until(lambda: "TESTSERIAL" in clipboard.text(), "the copy with private values")
    nerd.fill("detailSearch", "HardwareModel")
    nerd.click("copy-HardwareModel")
    wait_until(lambda: clipboard.text() == "D17AP", "the copy of one value")


def test_the_page_overview_gets_technical_lines(
    driver: Driver, window: Window, iphone: SimulatedIPhone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nerd_stats, "BATTERY_SECONDS", 0.2)
    iphone.values |= {"HardwareModel": "D17AP", "PhoneNumber": "+420111"}
    power = {"Voltage": 4000, "InstantAmperage": 1500}
    iphone.registry = {
        "product": {"raw-panel-serial-number": b"G9QPANELSERIAL+A\0", "oled-display": b"\1\0\0\0"},
        "AppleH16CamIn": {"ISPFirmwareVersion": "6.104"},
        "IOPMPowerSource": power,
    }
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    driver.wait_idle()
    blocks = ("batteryFacts", "storageFacts", "displayFacts", "partFacts", "systemFacts")
    assert not any(driver.item(name).isVisible() for name in blocks)
    driver.click("nerdStats")
    wait_until(lambda: all(driver.item(name).isVisible() for name in blocks), "the lines")
    assert driver.text("fact-panel-maker") == "Probably Samsung (code G9Q)"
    assert driver.text("fact-ISPFirmwareVersion") == "6.104"
    assert driver.text("fact-HardwareModel") == "D17AP"
    assert driver.text("fact-power") == "6.0 W in"
    power["InstantAmperage"] = 2000
    wait_until(lambda: driver.text("fact-power") == "8.0 W in", "the next measurement")

    shown = "Hidden. Click to show."
    assert (driver.text("fact-raw-panel-serial-number"), driver.text("fact-PhoneNumber")) == (shown, shown)
    driver.click("fact-raw-panel-serial-number")
    wait_until(lambda: driver.text("fact-raw-panel-serial-number") == "G9QPANELSERIAL", "the value")

    driver.open("Backup")
    wait_until(lambda: window.nerd.measures_battery is False, "the end of the measurement")
    driver.open("Overview")
    wait_until(lambda: window.nerd.measures_battery, "the measurement")
    driver.click("nerdStats")
    wait_until(lambda: not any(driver.item(name).isVisible() for name in blocks), "the end of the lines")
    assert window.nerd.measures_battery is False


def test_the_overview_scrolls_if_the_lines_need_more_space(nerd: Driver, iphone: SimulatedIPhone) -> None:
    del iphone
    nerd.root.setHeight(nerd.root.minimumHeight())
    area = nerd.item("overviewArea")
    wait_until(lambda: nerd.item("systemFacts").isVisible(), "the lines")
    wait_until(lambda: area.property("contentHeight") > area.height(), "the longer page")
    nerd.click("nerdStats")
    wait_until(lambda: area.property("contentHeight") == area.height(), "the page that fits")


def test_the_list_of_another_device_does_not_stay(nerd: Driver, window: Window, usbmuxd: SimulatedUsbmuxd) -> None:
    open_details(nerd, window)
    usbmuxd.devices.clear()
    wait_until(lambda: window.controller.property("udid") == "", "the removal")
    assert window.nerd.property("details") == []


def test_the_panel_shows_a_connection_over_wifi(
    application: QGuiApplication,
    wifi_iphone: tuple[SimulatedIPhone, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del application
    device, address = wifi_iphone
    monkeypatch.setattr(awake, "RENEW_SECONDS", 0.2)
    settings.save(settings.Settings("", {device.udid: "Test iPhone"}, nerd_stats=True))
    window = Window()
    driver = Driver(window)
    try:
        driver.wait_idle()
        window.controller.connectWireless(device.udid, address)
        wait_until(lambda: " ms" in driver.text("nerdConnection"), "the response time")
        assert driver.text("nerdConnection").startswith("Wi-Fi")
        assert "stays awake" in driver.text("nerdConnection")
        assert address not in driver.text("nerdAddress")
        driver.click("nerdAddress")
        wait_until(lambda: driver.text("nerdAddress") == address, "the address")
        # Without the shared connection, a second one could end the services of running work.
        window.controller.setKeepAwake(False)
        wait_until(lambda: "can sleep" in driver.text("nerdConnection"), "the state")
        wait_until(lambda: " ms" not in driver.text("nerdConnection"), "no question to the device")
    finally:
        window.close()


def test_the_smallest_window_has_space_for_the_panel(nerd: Driver) -> None:
    nerd.root.setWidth(nerd.root.minimumWidth())
    nerd.root.setHeight(nerd.root.minimumHeight())
    wait_until(lambda: " ms" in nerd.text("nerdConnection"), "the response time")

    def fits() -> bool:
        name, panel = nerd.item("deviceName"), nerd.item("nerdPanel")
        end = name.mapToScene(name.boundingRect().topRight()).x()
        start = panel.mapToScene(panel.boundingRect().topLeft()).x()
        right = panel.mapToScene(panel.boundingRect().topRight()).x()
        return name.width() >= 120 and end <= start and right <= nerd.root.width() - 16

    wait_until(fits, "the panel to fit")
    label = nerd.item("nerdConnection")
    # A new text gets its space in the next frame.
    wait_until(lambda: not QObject.property(label, "truncated"), "the whole text")


def test_the_page_backup_describes_the_files_and_the_timer(
    nerd: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin/systemctl"
    install_program(
        program,
        '#!/bin/sh\ncase "$*" in *show*timer*) echo NextElapseUSecRealtime=Tue 20:00;;\n'
        "*show*) echo NRestarts=2;; esac\n",
    )
    monkeypatch.setenv("PATH", f"{program.parent}{os.pathsep}{os.environ['PATH']}")
    create_backup(iphone.backup_source, [])
    nerd.open("Backup")
    assert not nerd.item("backupFacts").isVisible()
    nerd.click("backUp")
    wait_until(lambda: nerd.item("backupFacts").isVisible(), "the lines after the backup")
    assert nerd.text("fact-Encrypted") == "No"
    assert int(nerd.text("fact-Files on this computer")) > 0
    nerd.wait_idle()
    nerd.click("schedule-daily")
    nerd.open("Overview")
    nerd.open("Backup")
    wait_until(lambda: nerd.item("scheduleFacts").isVisible(), "the lines of the timer")
    assert nerd.text("fact-Next start") == "Tue 20:00"
    assert nerd.text("fact-Tries after a problem") == "2"
    del window


def test_photos_apps_and_files_get_technical_lines(nerd: Driver, iphone: SimulatedIPhone) -> None:
    (iphone.media / "DCIM/100APPLE").mkdir(parents=True)
    (iphone.media / "DCIM/100APPLE/IMG_1.HEIC").write_bytes(bytes(1_234_567))
    (iphone.media / "DCIM/100APPLE/IMG_1.MOV").write_bytes(bytes(2_000_000))
    iphone.apps["com.example.notes"] |= {"CFBundleVersion": "77", "MinimumOSVersion": "17.0"}

    nerd.open("Photos")
    wait_until(lambda: nerd.text("photoFormats") == "MOV 1 (2.0 MB) · HEIC 1 (1.2 MB)", "the formats")
    nerd.wait_idle()
    nerd.item("photo-IMG_1.HEIC").metaObject().invokeMethod(nerd.item("photo-IMG_1.HEIC"), "doubleClicked")
    wait_until(lambda: nerd.item("previewFacts").isVisible(), "the lines of the preview")
    assert "/DCIM/100APPLE/IMG_1.HEIC: 1,234,567 bytes" in nerd.text("previewFacts")
    assert nerd.text("previewFacts").startswith("Taken 20")
    nerd.click("closePreview")
    wait_until(lambda: not nerd.item("previewFacts").isVisible(), "the end of the preview")

    nerd.open("Apps")
    expected = "build 77 · needs iOS 17.0 · app 1,500,000,000 bytes · data 500,000,000 bytes"
    wait_until(lambda: nerd.text("technical-com.example.notes") == expected, "the lines of the app")
    nerd.wait_idle()

    nerd.open("Files")
    wait_until(lambda: nerd.item("technical-DCIM").isVisible(), "the lines of the files")
    assert "bytes" not in nerd.text("technical-DCIM")
    nerd.wait_idle()
    nerd.click("nerdStats")
    wait_until(lambda: not nerd.item("technical-DCIM").isVisible(), "the end of the lines")


def test_the_page_data_describes_the_databases(nerd: Driver, window: Window, home: Path) -> None:
    content = sms_database()
    for name, files in (("full", [BackupFile("HomeDomain", "Library/SMS/sms.db", content)]), ("other", [])):
        create_backup(home / "iPhone Backups" / name, files)
    window.controller.loadBackups()
    wait_until(lambda: len(window.controller.property("savedBackups")) == 2, "the backups")
    names = [Path(str(item["identifier"])).name for item in window.controller.property("savedBackups")]
    window.controller.selectBackup(names.index("full"))
    nerd.open("Data")
    assert not nerd.item("recordFacts").isVisible()
    nerd.click("view")
    wait_until(lambda: nerd.item("recordFacts").isVisible(), "the lines")
    first, second = nerd.text("recordFacts").splitlines()
    assert " records, read in " in first
    assert second == f"HomeDomain/Library/SMS/sms.db: {len(content):,} bytes"
    window.controller.selectBackup(names.index("other"))
    wait_until(lambda: not nerd.item("recordFacts").isVisible(), "the end of the lines")


def test_the_page_manage_describes_profiles_and_the_identity(
    nerd: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    file = tmp_path / "team.mobileprovision"
    file.write_bytes(b"\x30\x82" + plistlib.dumps({"UUID": "AB-1", "Name": "Team"}) + b"\x00sig")
    profile = plistlib.loads(profiles.kiosk("com.example.notes")) | {"PayloadOrganization": "Test School"}
    iphone.profiles[profile["PayloadIdentifier"]] = profile
    nerd.open("Manage")
    assert not nerd.item("identityFacts").isVisible()
    window.manage.createIdentity("school", "Test School")
    wait_until(lambda: nerd.text("identityFacts").startswith("Certificate until 20"), "the identity")
    nerd.click("loadProfiles")
    name = f"technical-{profile['PayloadIdentifier']}"
    wait_until(lambda: nerd.text(name) == f"Test School · {profile['PayloadUUID']}", "the profile")
    nerd.wait_idle()
    window.manage.installProvisioning(QUrl.fromLocalFile(file))
    nerd.wait_idle()
    nerd.click("showProvisioning")
    wait_until(lambda: nerd.item("technical-AB-1").isVisible(), "the provisioning profile")


def test_the_page_tools_counts_the_lines_of_the_log(nerd: Driver, iphone: SimulatedIPhone) -> None:
    iphone.log_lines = [f"kernel: line {number}" for number in range(1200)]
    nerd.open("Tools")
    assert not nerd.item("logFacts").isVisible()
    nerd.click("toggleLog")
    wait_until(lambda: "1,200 lines, the last 500 are kept" in nerd.text("logFacts"), "all lines")
    wait_until(lambda: " lines/s · " in nerd.text("logFacts"), "the speed")
    nerd.click("toggleLog")
    wait_until(lambda: nerd.text("logFacts") == "1,200 lines, the last 500 are kept", "the end of the log")


def test_the_page_blueprints_describes_the_files(nerd: Driver, window: Window, tmp_path: Path) -> None:
    file = tmp_path / "kiosk.mobileconfig"
    file.write_bytes(profiles.kiosk("com.example.notes"))
    blueprints.create("class")
    blueprints.add("class", file)
    window.blueprints.load()
    nerd.open("Blueprints")
    wait_until(lambda: nerd.item("technical-kiosk.mobileconfig").isVisible(), "the line of the file")
    assert nerd.text("technical-kiosk.mobileconfig").startswith(f"{file.stat().st_size:,} bytes · 20")


def test_the_page_move_describes_the_backup(nerd: Driver, window: Window, home: Path) -> None:
    taken = datetime(2026, 12, 28, 16, 30, tzinfo=UTC)
    info: dict[str, object] = {
        "Device Name": "Old",
        "Product Type": "iPhone15,2",
        "Product Version": "18.5",
        "Build Version": "22F76",
        "Last Backup Date": taken.replace(tzinfo=None),
    }
    create_backup(home / "iPhone Backups/00008110-0000000000000AAA", [], info=info)
    window.controller.loadBackups()
    nerd.open("Move")
    nerd.click("moveSkip")
    nerd.click("moveUseBackup")
    wait_until(lambda: nerd.item("moveFacts").isVisible(), "the line of the backup")
    assert (
        nerd.text("moveFacts") == f"iPhone15,2 · iOS 18.5 · build 22F76 · backup of {taken.astimezone():%Y-%m-%d %H:%M}"
    )


def test_the_page_update_describes_the_download(nerd: Driver, monkeypatch: pytest.MonkeyPatch) -> None:
    server = FirmwareServer()
    monkeypatch.setattr(ios_update, "CATALOG", server.address + "/v4/device/{}")
    monkeypatch.setattr(ios_update, "DOWNLOADS", server.address + "/")
    try:
        server.offer("18.6")
        nerd.open("Update")
        assert not nerd.item("updateFacts").isVisible()
        nerd.click("lookForUpdate")
        wait_until(lambda: nerd.item("updateFacts").isVisible(), "the lines of the update")
        assert "18.6.ipsw" in nerd.text("updateFacts")
        assert hashlib.sha256(CONTENT).hexdigest() in nerd.text("updateFacts")
    finally:
        server.close()

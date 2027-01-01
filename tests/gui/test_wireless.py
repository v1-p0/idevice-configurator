# ABOUTME: Drives the connection over Wi-Fi, and the settings that the app remembers, in the real window.
# ABOUTME: The device is on a loopback address, because the tests cannot use Bonjour.
from pathlib import Path

import pytest
from driver import Driver, wait_until
from pymobiledevice3.exceptions import DeviceNotFoundError
from pymobiledevice3.lockdown import TcpLockdownClient, create_using_mobdev2
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from simulator import SimulatedIPhone, SimulatedNetwork, SimulatedUsbmuxd

from idevice_configurator import awake
from idevice_configurator import device as device_module
from idevice_configurator.gui import settings
from idevice_configurator.gui.window import Window


def test_wifi_connections_are_allowed(driver: Driver, iphone: SimulatedIPhone) -> None:
    assert driver.text("wifi") == "Allow Wi-Fi"
    driver.click("wifi")
    wait_until(lambda: driver.text("wifi") == "Stop Wi-Fi", "the switch")
    assert iphone.wifi_connections is True


def test_a_known_device_is_used_without_a_cable(
    application: QGuiApplication, usbmuxd: SimulatedUsbmuxd, wifi_iphone: tuple[SimulatedIPhone, str]
) -> None:
    del application
    device, address = wifi_iphone
    usbmuxd.devices.append(device)
    first = Window()
    wait_until(lambda: Driver(first).text("deviceName") == "Test iPhone", "the device")
    first.close()

    usbmuxd.devices.clear()
    second = Window()
    driver = Driver(second)
    wait_until(lambda: "No device" in driver.text("deviceDetails"), "the removal")
    driver.click("wireless")
    driver.fill("address", address)
    driver.click("wirelessDialogAccept")
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device on the network")
    second.controller.poll()
    driver.open("Apps")
    wait_until(lambda: bool(second.apps.property("items")), "the apps")
    assert second.controller.property("udids") == [device.udid]
    second.close()


@pytest.fixture
def phone(
    wifi_iphone: tuple[SimulatedIPhone, str], monkeypatch: pytest.MonkeyPatch
) -> tuple[SimulatedIPhone, str, dict[str, str]]:
    """A known device on the network. The search finds only the address in the dictionary."""
    device, address = wifi_iphone
    settings.save(settings.Settings("", {device.udid: "Test iPhone"}))
    announced: dict[str, str] = {}

    async def connect(host: str | None, udid: str) -> TcpLockdownClient:
        if host is None and udid not in announced:
            raise DeviceNotFoundError(udid)
        return await create_using_mobdev2(host or announced[udid], udid)

    monkeypatch.setattr(device_module, "create_using_mobdev2", connect)
    # At another address than the fixture, so the test can remove the device from the network.
    return device, address.rsplit(".", 1)[0] + ".255", announced


def test_a_sleeping_device_is_connected_again(
    application: QGuiApplication,
    usbmuxd: SimulatedUsbmuxd,
    phone: tuple[SimulatedIPhone, str, dict[str, str]],
) -> None:
    del application, usbmuxd
    device, address, announced = phone
    network = SimulatedNetwork(device, address)
    window = Window()
    driver = Driver(window)
    driver.wait_idle()
    try:
        window.controller.connectWireless(device.udid, address)
        wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
        network.close()
        driver.open("Apps")
        wait_until(lambda: "Test iPhone is asleep or not on this network" in driver.text("message"), "the message")
        driver.wait_idle()
        window.controller.poll()
        assert driver.text("deviceName") == "Test iPhone"
        assert window.controller.property("asleep")

        moved = address.rsplit(".", 1)[0] + ".254"
        network = SimulatedNetwork(device, moved)
        announced[device.udid] = moved
        wait_until(lambda: not window.controller.property("asleep"), "the connection")
        wait_until(lambda: bool(window.apps.property("items")), "the apps, without a click")
        assert window.controller.address(device.udid).host == moved
    finally:
        window.close()
        network.close()


def test_a_device_stays_awake_while_it_is_used_and_the_user_can_stop_that(
    application: QGuiApplication,
    usbmuxd: SimulatedUsbmuxd,
    phone: tuple[SimulatedIPhone, str, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del application, usbmuxd
    device, address, _ = phone
    monkeypatch.setattr(awake, "RENEW_SECONDS", 0.2)
    network = SimulatedNetwork(device, address)
    window = Window()
    driver = Driver(window)
    driver.wait_idle()
    try:
        window.controller.connectWireless(device.udid, address)
        wait_until(lambda: len(device.assertions) >= 3, "the renewed requests")
        assert device.assertions[0]["AssertionTypeKey"] == "AMDPowerAssertionTypeWirelessSync"
        assert device.assertions[0]["AssertionTimeoutKey"] == awake.ASSERTION_SECONDS
        driver.wait_idle()
        # The shared connection must not show an old name.
        window.controller.rename("Renamed")
        wait_until(lambda: driver.text("deviceName") == "Renamed", "the name")

        driver.click("wireless")
        driver.click("keepAwake")
        driver.click("wirelessDialogCancel")
        wait_until(lambda: device.awake == 0, "the end of the request")
        assert settings.load().keep_awake is False
        driver.open("Apps")
        wait_until(lambda: bool(window.apps.property("items")), "the apps")
        window.controller.setKeepAwake(True)
        wait_until(lambda: device.awake == 1, "the new request")
    finally:
        window.close()
        wait_until(lambda: device.awake == 0, "the end with the app")
        network.close()


def test_a_device_that_leaves_the_network_is_noticed_without_a_click(
    application: QGuiApplication,
    usbmuxd: SimulatedUsbmuxd,
    phone: tuple[SimulatedIPhone, str, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del application, usbmuxd
    device, address, _ = phone
    monkeypatch.setattr(awake, "RENEW_SECONDS", 0.2)
    network = SimulatedNetwork(device, address)
    window = Window()
    driver = Driver(window)
    driver.wait_idle()
    try:
        window.controller.connectWireless(device.udid, address)
        wait_until(lambda: device.awake == 1, "the request")
        driver.wait_idle()
        network.close()
        wait_until(lambda: "is asleep" in driver.text("message"), "the message")
    finally:
        window.close()


def test_a_device_that_refuses_the_request_still_works(
    application: QGuiApplication,
    usbmuxd: SimulatedUsbmuxd,
    phone: tuple[SimulatedIPhone, str, dict[str, str]],
) -> None:
    del application, usbmuxd
    device, address, _ = phone
    del device.services["com.apple.mobile.assertion_agent"]
    network = SimulatedNetwork(device, address)
    window = Window()
    driver = Driver(window)
    driver.wait_idle()
    try:
        window.controller.connectWireless(device.udid, address)
        wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
        driver.open("Apps")
        wait_until(lambda: bool(window.apps.property("items")), "the apps")
        assert not window.controller.property("asleep")
    finally:
        window.close()
        network.close()


def test_a_device_that_sleeps_from_the_start_appears_later(
    application: QGuiApplication,
    usbmuxd: SimulatedUsbmuxd,
    phone: tuple[SimulatedIPhone, str, dict[str, str]],
) -> None:
    del application, usbmuxd
    device, address, announced = phone
    window = Window()
    driver = Driver(window)
    driver.wait_idle()
    window.controller.connectWireless(device.udid, "")
    wait_until(lambda: "is asleep" in driver.text("message"), "the message")
    network = SimulatedNetwork(device, address)
    try:
        announced[device.udid] = address
        wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
        assert "Test iPhone is connected." in driver.text("message")
    finally:
        window.close()
        network.close()


def test_the_backup_folder_is_remembered(
    application: QGuiApplication, usbmuxd: SimulatedUsbmuxd, tmp_path: Path
) -> None:
    del application, usbmuxd
    first = Window()
    first.controller.chooseDirectory(QUrl.fromLocalFile(tmp_path / "elsewhere"))
    first.close()
    second = Window()
    assert second.controller.property("directory") == str(tmp_path / "elsewhere")
    second.close()


def test_damaged_settings_are_ignored(application: QGuiApplication, usbmuxd: SimulatedUsbmuxd, home: Path) -> None:
    del application, usbmuxd
    file = home / "config/idevice-configurator/settings.json"
    file.parent.mkdir(parents=True)
    file.write_text('{"directory": 5, "devices": []}')
    window = Window()
    assert window.controller.property("directory") == str(home / "iPhone Backups")
    window.close()

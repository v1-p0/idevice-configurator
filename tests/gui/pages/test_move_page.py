# ABOUTME: Moves a backup from one simulated iPhone to another in the real window.
# ABOUTME: The checks must stop a wrong device, and the page must keep its backup when the selected device changes.
from pathlib import Path

import pytest
from backup_factory import create_backup
from driver import Driver, wait_until
from simulator import SimulatedIPhone, SimulatedUsbmuxd

from idevice_configurator.gui.move_page import DONE
from idevice_configurator.gui.window import Window


@pytest.fixture
def second(usbmuxd: SimulatedUsbmuxd, tmp_path: Path, iphone: SimulatedIPhone) -> SimulatedIPhone:
    del iphone
    device = SimulatedIPhone(tmp_path, udid="00008110-00000000000000BB")
    device.values["DeviceName"] = "Second"
    usbmuxd.devices.append(device)
    return device


def select(driver: Driver, window: Window, udid: str) -> None:
    driver.wait_idle()
    wait_until(lambda: udid in window.controller.property("udids"), "the device in the list")
    window.controller.select(udid)
    driver.wait_idle()


def to_new_device(driver: Driver, window: Window, home: Path, second: SimulatedIPhone, password: str = "") -> None:
    """Up to step 3, with a saved backup and the second device selected."""
    create_backup(home / "iPhone Backups/00008110-0000000000000AAA", [], password)
    window.controller.loadBackups()
    driver.open("Move")
    driver.click("moveSkip")
    driver.click("moveUseBackup")
    select(driver, window, second.udid)


def confirm(driver: Driver, name: str) -> None:
    driver.click("moveRestore")
    assert not driver.item("typedConfirmationAccept").property("enabled")
    driver.fill("typedName", name)
    driver.click("typedConfirmationAccept")


def test_a_device_moves_with_a_new_encrypted_backup(
    driver: Driver, window: Window, iphone: SimulatedIPhone, second: SimulatedIPhone
) -> None:
    create_backup(iphone.backup_source, [], "secret")
    # The new device has its own older backup. The page must not switch to it.
    create_backup(Path(str(window.controller.property("directory"))) / second.udid, [])
    driver.open("Move")
    assert "never tested" in driver.item("moveNote").property("text")
    driver.click("moveEncrypt")
    driver.fill("newPassword", "secret")
    driver.fill("repeatedPassword", "secret")
    driver.click("encryptionDialogAccept")
    wait_until(lambda: iphone.will_encrypt, "the encryption")
    driver.wait_idle()
    driver.click("moveUseOld")
    driver.click("moveBackUp")
    wait_until(lambda: "Backup complete" in driver.text("message"), "the backup")
    wait_until(lambda: iphone.udid in driver.item("moveBackups").property("selected"), "the backup in the menu")
    driver.click("moveUseBackup")
    select(driver, window, second.udid)
    assert not driver.item("moveUseNew").property("enabled")
    driver.click("moveCheck")
    driver.click("moveUseNew")
    confirm(driver, "Second")
    driver.fill("movePasswordField", "secret")
    driver.click("movePasswordAccept")
    wait_until(lambda: window.move.property("step") == DONE, "the end of the restore")
    assert second.restored_manifest == (iphone.backup_source / "Manifest.plist").read_bytes()
    assert iphone.restore_options is None


def test_a_failed_check_keeps_the_restore_off(
    driver: Driver, window: Window, second: SimulatedIPhone, home: Path
) -> None:
    to_new_device(driver, window, home, second)
    second.find_my = True
    driver.click("moveCheck")
    wait_until(lambda: any("Find My is on" in c["text"] for c in window.move.property("checks")), "the checks")
    driver.wait_idle()
    assert not driver.item("moveUseNew").property("enabled")
    second.find_my = False
    driver.click("moveCheck")
    driver.click("moveUseNew")
    second.find_my = True  # after the checks that the user saw
    confirm(driver, "Second")
    wait_until(lambda: "Nothing was changed. Find My is on" in driver.text("message"), "the refusal")
    assert second.restore_options is None


def test_a_device_that_was_not_checked_is_not_restored(
    driver: Driver, window: Window, iphone: SimulatedIPhone, second: SimulatedIPhone, home: Path
) -> None:
    to_new_device(driver, window, home, second)
    driver.click("moveCheck")
    driver.click("moveUseNew")
    select(driver, window, iphone.udid)
    wait_until(lambda: "did not pass the checks" in driver.text("moveSummary"), "the text")
    assert not driver.item("moveRestore").property("enabled")
    window.move.restore(iphone.udid, "")
    assert "Nothing was changed" in driver.text("message")
    assert iphone.restore_options is None


def test_a_wrong_password_changes_nothing(driver: Driver, window: Window, second: SimulatedIPhone, home: Path) -> None:
    to_new_device(driver, window, home, second, "secret")
    driver.click("moveCheck")
    driver.click("moveUseNew")
    confirm(driver, "Second")
    driver.fill("movePasswordField", "wrong")
    driver.click("movePasswordAccept")
    wait_until(lambda: "does not unlock" in driver.text("message"), "the error")
    assert second.restore_options is None

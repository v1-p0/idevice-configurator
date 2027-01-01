# ABOUTME: Drives the page that builds and removes profiles, supervises and erases, against the simulated iPhone.
# ABOUTME: Erase and restore need the typed name of the device, so the tests also cover a wrong name.
import plistlib
from pathlib import Path

from backup_factory import app_files, create_backup
from driver import Driver, shows, wait_until
from PySide6.QtCore import QUrl
from simulator import SimulatedIPhone, SimulatedUsbmuxd

from idevice_configurator import identity, profiles
from idevice_configurator.gui.window import Window


def test_a_profile_file_is_installed_and_removed(
    driver: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    file = tmp_path / "kiosk.mobileconfig"
    file.write_bytes(profiles.kiosk("com.example.notes"))
    driver.open("Manage")
    driver.wait_idle()
    window.manage.installFile(QUrl.fromLocalFile(file))
    wait_until(lambda: "approve the profile" in driver.text("message"), "the installation")
    driver.click("loadProfiles")
    wait_until(lambda: bool(window.manage.property("profiles")), "the profiles")
    driver.click("removeProfile-idevice-configurator.kiosk")
    driver.confirm()
    wait_until(lambda: iphone.profiles == {}, "the removal")


def test_a_wifi_profile_is_built_in_a_dialog(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.open("Manage")
    driver.click("buildWifi")
    driver.fill("ssid", "Home & <Garden>")
    driver.fill("wifiPassword", "long password")
    driver.click("wifiDialogAccept")
    wait_until(lambda: bool(iphone.profiles), "the profile")
    (profile,) = iphone.profiles.values()
    assert profile["PayloadContent"][0]["SSID_STR"] == "Home & <Garden>"
    assert profile["PayloadContent"][0]["Password"] == "long password"
    wait_until(lambda: driver.item("wifiPassword").property("text") == "", "the dialog to forget the password")


def test_the_name_for_an_erase_can_be_typed_at_once(driver: Driver, iphone: SimulatedIPhone) -> None:
    del iphone
    driver.open("Manage")
    driver.click("erase")
    driver.type_at_once("typedConfirmation", "test")
    assert driver.text("typedName") == "test"
    driver.click("typedConfirmationCancel")


def test_restrictions_are_chosen_from_the_list(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.open("Manage")
    driver.click("buildRestrictions")
    driver.fill("restrictionSearch", "allowCamera")
    wait_until(lambda: driver.item("restriction-allowCamera").isVisible(), "the search")
    driver.click("restriction-allowCamera")
    driver.click("restrictionsDialogAccept")
    wait_until(lambda: bool(iphone.profiles), "the profile")
    assert iphone.profiles["idevice-configurator.restrictions"]["PayloadContent"][0]["allowCamera"] is False


def test_an_erased_device_is_supervised_and_then_managed_silently(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.open("Manage")
    driver.click("newIdentity")
    driver.fill("identityName", "school")
    driver.fill("organization", "Test School")
    driver.click("identityDialogAccept")
    wait_until(lambda: [item.name for item in identity.list_all()] == ["school"], "the identity")
    driver.click("supervise")
    driver.confirm()
    wait_until(lambda: driver.text("supervision") == "Supervised by Test School", "the supervision")
    driver.click("buildKiosk")
    driver.fill("kioskApp", "com.example.notes")
    driver.click("kioskDialogAccept")
    wait_until(lambda: bool(iphone.profiles), "the profile")
    assert iphone.prompted_installs == 0


def test_erase_needs_the_name_of_the_device(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.open("Manage")
    driver.click("erase")
    driver.fill("typedName", "Another iPhone")
    assert driver.item("typedConfirmationAccept").property("enabled") is False
    driver.fill("typedName", "Test iPhone")
    driver.click("typedConfirmationAccept")
    wait_until(lambda: iphone.erased, "the erase")


def test_erase_and_restore_refuse_a_device_that_was_not_confirmed(
    driver: Driver, window: Window, iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path: Path, home: Path
) -> None:
    create_backup(home / "iPhone Backups/saved", app_files())
    driver.click("refresh")
    driver.open("Manage")
    driver.click("erase")
    driver.fill("typedName", "Test iPhone")
    other = SimulatedIPhone(tmp_path, udid="00008110-0000000000000002")
    usbmuxd.devices[:] = [other]
    window.controller.poll()
    wait_until(lambda: window.controller.property("udid") == other.udid, "the other device")
    driver.wait_idle()
    driver.click("typedConfirmationAccept")
    wait_until(lambda: "not the device" in driver.text("message"), "the refusal")
    window.care.restore(iphone.udid, "saved", "", "")
    window.care.restore(other.udid, "another backup", "", "")
    driver.wait_idle()
    assert not other.erased
    assert other.restore_options is None


def test_the_wallpaper_needs_an_identity(
    driver: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    driver.open("Manage")
    driver.wait_idle()
    assert not driver.item("wallpaper").property("enabled")
    window.manage.createIdentity("school", "Test School")
    window.manage.supervise(iphone.udid)
    wait_until(lambda: bool(iphone.supervisor_certificates), "the supervision")
    driver.wait_idle()
    assert driver.item("wallpaper").property("enabled")
    file = tmp_path / "picture.png"
    file.write_bytes(b"\x89PNG\r\n\x1a\nx")
    window.manage.setWallpaper(QUrl.fromLocalFile(file))
    wait_until(lambda: driver.text("message") == "The wallpaper is set.", "the wallpaper")
    assert iphone.wallpapers == [(3, file.read_bytes())]


def test_provisioning_profiles_are_installed_and_removed(
    driver: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    file = tmp_path / "team.mobileprovision"
    file.write_bytes(b"\x30\x82" + plistlib.dumps({"UUID": "AB-1", "Name": "<b>Team</b>"}) + b"\x00sig")
    driver.open("Manage")
    driver.wait_idle()
    driver.click("showProvisioning")
    driver.wait_idle()
    window.manage.installProvisioning(QUrl.fromLocalFile(file))
    wait_until(shows(driver, "<b>Team</b>"), "the profile as plain text")
    driver.click("removeProvisioning-AB-1")
    driver.confirm()
    wait_until(lambda: iphone.provisioning == {}, "the removal")


def test_a_forgotten_passcode_is_removed(driver: Driver, window: Window, iphone: SimulatedIPhone) -> None:
    driver.open("Manage")
    driver.wait_idle()
    assert not driver.item("clearPasscode").property("enabled")
    window.manage.createIdentity("school", "Test School")
    window.manage.supervise(iphone.udid)
    wait_until(lambda: bool(iphone.supervisor_certificates), "the supervision")
    driver.wait_idle()
    driver.click("saveToken")
    driver.confirm()
    wait_until(lambda: "unlock token" in driver.text("message"), "the token")
    driver.wait_idle()
    iphone.passcode_set = True
    driver.click("clearPasscode")
    driver.fill("typedName", "Test iPhone")
    driver.click("typedConfirmationAccept")
    wait_until(lambda: not iphone.passcode_set, "the removal")


def test_a_network_name_that_a_profile_cannot_contain_is_reported(
    driver: Driver, window: Window, iphone: SimulatedIPhone
) -> None:
    driver.open("Manage")
    window.manage.installWifi("a\x01b", "", False)
    wait_until(lambda: "cannot contain" in driver.text("message"), "the reason")
    assert not iphone.profiles

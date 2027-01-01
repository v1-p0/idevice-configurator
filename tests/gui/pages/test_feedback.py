# ABOUTME: Tests of what the window tells the user: empty lists, dangerous actions, work in progress and names.
# ABOUTME: They also check that a restore starts with the backup of the selected device.
from pathlib import Path

from backup_factory import app_files, create_backup
from driver import Driver, shows, wait_until
from PySide6.QtCore import QPointF
from PySide6.QtQuick import QQuickItem
from simulator import SimulatedIPhone, SimulatedUsbmuxd

from idevice_configurator.gui.window import Window

FIRST_IN_THE_LIST = "00008110-0000000000000001"


def test_the_backup_of_the_selected_device_is_preselected(
    driver: Driver, window: Window, iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path: Path, home: Path
) -> None:
    other = SimulatedIPhone(tmp_path, udid=FIRST_IN_THE_LIST)
    usbmuxd.devices.append(other)
    for udid in (iphone.udid, other.udid):
        create_backup(home / "iPhone Backups" / udid, app_files())
    driver.open("Backup")
    driver.click("refresh")
    wait_until(lambda: iphone.udid in driver.item("restoreMenu").property("selected"), "the backup of the device")
    driver.wait_idle()

    window.controller.selectBackup(0)
    driver.click("refresh")
    driver.wait_idle()
    assert other.udid in driver.item("restoreMenu").property("selected"), "a choice of the user stays"

    window.controller.select(other.udid)
    driver.wait_idle()
    window.controller.select(iphone.udid)
    wait_until(lambda: iphone.udid in driver.item("restoreMenu").property("selected"), "the backup after a change")


def test_an_empty_list_says_that_it_is_empty(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.apps.clear()
    for page, text in (
        ("Apps", "No apps are installed."),
        ("Files", "This folder is empty."),
        ("Manage", "No profiles are installed."),
    ):
        driver.open(page)
        wait_until(shows(driver, text), f"the text on {page}")


def test_a_list_that_could_not_be_read_is_not_called_empty(driver: Driver, iphone: SimulatedIPhone) -> None:
    del iphone.services["com.apple.mobile.installation_proxy"]
    driver.open("Apps")
    wait_until(lambda: driver.text("message") not in {"", "Reading the apps."}, "the error")
    assert not driver.item("appsEmpty").isVisible()


def test_an_action_that_destroys_data_looks_dangerous(driver: Driver) -> None:
    driver.open("Apps")
    wait_until(shows(driver, "Notes Example"), "the apps")
    driver.click("remove-com.example.notes")
    assert driver.item("confirmationAccept").property("destructive")
    driver.click("confirmationCancel")
    driver.open("Overview")
    driver.click("restart")
    assert not driver.item("confirmationAccept").property("destructive")


def test_work_in_progress_is_visible(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.hold_backup = True
    driver.open("Backup")
    assert not driver.item("working").property("running")
    driver.click("backUp")
    wait_until(lambda: driver.item("working").property("running"), "the sign of work")
    driver.click("cancel")
    wait_until(lambda: not driver.item("working").property("running"), "the end")


def test_the_list_shows_the_name_of_a_known_device(
    driver: Driver, window: Window, iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path: Path
) -> None:
    other = SimulatedIPhone(tmp_path, udid=FIRST_IN_THE_LIST)
    other.values["DeviceName"] = "<b>Spare</b>"
    usbmuxd.devices.append(other)
    driver.click("refresh")
    driver.wait_idle()
    window.controller.select(other.udid)
    driver.wait_idle()
    window.controller.select(iphone.udid)
    driver.wait_idle()
    assert shows(driver, "<b>Spare</b>")()
    assert shows(driver, "…0000000001")()


def test_the_label_of_a_check_box_is_level_with_its_box(driver: Driver) -> None:
    driver.open("Data")
    box = driver.item("withFiles")

    def middle(item: QQuickItem) -> float:
        return item.mapToScene(QPointF(0, item.height() / 2)).y()

    (label,) = [item for item in box.findChildren(QQuickItem) if item.property("text") == box.property("text")]
    wait_until(lambda: abs(middle(label) - middle(box.property("indicator"))) <= 1, "the label to be level")


def test_an_error_looks_different_from_a_success(driver: Driver, window: Window, iphone: SimulatedIPhone) -> None:
    driver.open("Tools")
    assert not driver.item("failure").isVisible()
    driver.click("pullMusic")
    wait_until(lambda: "no music library" in driver.text("message"), "the error")
    assert driver.item("failure").isVisible()
    driver.click("saveHomeScreen")
    wait_until(lambda: "Saved" in driver.text("message"), "the success")
    assert not driver.item("failure").isVisible()
    window.care.restore("another device", "saved", "", "")
    wait_until(driver.item("failure").isVisible, "the refusal")
    assert iphone.restore_options is None


def test_export_formats_have_names(driver: Driver, window: Window) -> None:
    names = {item["suffix"]: item["name"] for item in window.controller.exportFormats("contacts")}
    assert names == {
        ".html": "Web page",
        ".pdf": "PDF",
        ".csv": "Table (CSV)",
        ".vcf": "Contacts (vCard)",
        ".jsonl": "Data (JSON)",
    }
    assert [item["suffix"] for item in window.controller.exportFormats("calendar")][-2:] == [".ics", ".jsonl"]
    driver.open("Data")
    assert driver.item("format").property("currentText") == "Web page"


def test_the_export_options_are_readable_in_the_smallest_window(driver: Driver) -> None:
    driver.root.setWidth(driver.root.minimumWidth())
    driver.open("Data")
    box = driver.item("withFiles")
    (label,) = [item for item in box.findChildren(QQuickItem) if item.property("text") == box.property("text")]
    # Before the layout, the label has the width of a wide window, and any text fits.
    wait_until(lambda: 0 < label.width() < 300, "the layout")
    assert not label.property("truncated")

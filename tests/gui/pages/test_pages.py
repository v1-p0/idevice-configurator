# ABOUTME: Drives the pages for the device, apps, files and tools in the real window, against the simulated iPhone.
# ABOUTME: Native file dialogs cannot be clicked, so those tests call the slot that the dialog calls.
from pathlib import Path

import pytest
from commands import install_fake_ipatool
from driver import Driver, shows, wait_until
from PySide6.QtCore import QBuffer, QPointF, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtQuick import QQuickItem
from simulator import SimulatedIPhone

from idevice_configurator.gui.window import Window

PANEL_MARGIN = 16


def picture(color: str) -> bytes:
    image = QImage(60, 130, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QBuffer()
    image.save(data, "PNG")  # pyright: ignore[reportArgumentType, reportCallIssue]
    return bytes(data.data().data())


def test_overview_shows_storage_and_battery(driver: Driver) -> None:
    assert driver.text("storage") == "free now of 128.0 GB"
    assert driver.item("batteryHealth").property("value") == "90 %"
    assert driver.text("free") == "32.0 GB"
    assert driver.item("temperature").property("value") == "29.5 °C"
    assert driver.text("charging") == "Charging with 15 W"
    assert driver.text("charge") == "81 %"
    for name, part in (("chargeBar", 0.81),):
        bar = driver.item(name)
        # The bar fills when the page opens.
        wait_until(lambda bar=bar, part=part: abs(bar.property("shown") - part) < 0.01, name)


def test_the_device_is_renamed(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.type("newName", "Kitchen")
    driver.click("rename")
    wait_until(lambda: driver.text("deviceName") == "kitchen", "the new name")
    assert iphone.values["DeviceName"] == "kitchen"


def test_a_restart_needs_a_confirmation(driver: Driver, iphone: SimulatedIPhone) -> None:
    driver.click("restart")
    assert iphone.power_requests == []
    driver.confirm()
    wait_until(lambda: iphone.power_requests == ["Restart"], "the restart")


def test_apps_are_listed_searched_and_removed(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.apps["com.example.other"] = {"CFBundleDisplayName": "<b>Other</b>", "ApplicationType": "User"}
    driver.open("Apps")
    wait_until(shows(driver, "Notes Example"), "the apps")
    wait_until(shows(driver, "<b>Other</b>"), "the name as plain text")
    driver.type("appSearch", "notes")
    wait_until(lambda: not shows(driver, "<b>Other</b>")(), "the search")
    driver.click("remove-com.example.notes")
    driver.confirm()
    wait_until(lambda: "com.example.notes" not in iphone.apps, "the removal")


def test_an_app_is_installed(driver: Driver, window: Window, tmp_path: Path) -> None:
    package = tmp_path / "app.ipa"
    package.write_bytes(b"PK\x05\x06" + bytes(18))
    window.apps.install(QUrl.fromLocalFile(package))
    driver.open("Apps")
    wait_until(shows(driver, "com.example.installed"), "the new app")


def test_the_documents_of_an_app_open_on_the_page_for_files(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.apps["com.example.notes"]["UIFileSharingEnabled"] = True
    documents = iphone.containers / "com.example.notes/Documents"
    documents.mkdir(parents=True)
    (documents / "note.txt").write_text("hi")
    driver.open("Apps")
    wait_until(shows(driver, "Documents"), "the button")
    driver.click("documents-com.example.notes")
    wait_until(shows(driver, "note.txt"), "the documents")
    assert driver.text("folder") == "com.example.notes: /Documents"
    driver.click("parentFolder")
    wait_until(lambda: driver.text("folder") == "/", "the media folder")


def test_files_are_browsed_copied_and_deleted(
    driver: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    folder = iphone.media / "Books"
    folder.mkdir()
    (folder / "book.epub").write_bytes(b"book")
    driver.open("Files")
    wait_until(lambda: bool(window.files.property("items")), "the folder")
    driver.click("file-Books")
    wait_until(shows(driver, "book.epub"), "the file")

    target = QUrl.fromLocalFile(tmp_path / "copies")
    window.files.pull("book.epub", target)
    wait_until(lambda: "Copied" in driver.text("message"), "the copy")
    assert (tmp_path / "copies/book.epub").read_bytes() == b"book"
    window.files.pull("book.epub", target)
    wait_until(lambda: "already exists" in driver.text("message"), "the refusal to overwrite")

    other = tmp_path / "other.epub"
    other.write_bytes(b"other")
    window.files.push([QUrl.fromLocalFile(other)])
    wait_until(shows(driver, "other.epub"), "the new file")
    assert (folder / "other.epub").read_bytes() == b"other"

    driver.click("delete-book.epub")
    assert (folder / "book.epub").exists()
    driver.confirm()
    wait_until(lambda: not (folder / "book.epub").exists(), "the deletion")


def test_all_photos_are_copied(driver: Driver, iphone: SimulatedIPhone, home: Path) -> None:
    (iphone.media / "DCIM/100APPLE").mkdir(parents=True)
    (iphone.media / "DCIM/100APPLE/IMG_0001.HEIC").write_bytes(b"photo")
    driver.open("Files")
    driver.click("pullPhotos")
    wait_until(lambda: "Copied" in driver.text("message"), "the copy")
    (photo,) = (home / "iPhone Exports").rglob("IMG_0001.HEIC")
    assert photo.read_bytes() == b"photo"


def test_the_log_runs_is_filtered_and_stops(driver: Driver) -> None:
    driver.open("Tools")
    driver.click("toggleLog")
    wait_until(lambda: "second line" in driver.text("log"), "the log")
    assert "first line" in driver.text("log")
    driver.type("logFilter", "second")
    wait_until(lambda: "first line" not in driver.text("log"), "the filter")
    driver.click("toggleLog")
    wait_until(lambda: driver.text("toggleLog") == "Start", "the end of the log")


def test_crash_reports_music_and_the_home_screen(
    driver: Driver, window: Window, iphone: SimulatedIPhone, home: Path
) -> None:
    driver.open("Tools")
    driver.click("pullMusic")
    wait_until(lambda: "no music library" in driver.text("message"), "the missing library")
    driver.click("pullCrashes")
    wait_until(lambda: "Copied" in driver.text("message"), "the crash reports")
    assert list((home / "iPhone Exports").rglob("pending.ips"))

    before = iphone.home_screen
    driver.click("saveHomeScreen")
    wait_until(lambda: "Saved" in driver.text("message"), "the layout")
    iphone.home_screen = []
    (layout,) = (home / "iPhone Exports").glob("*home screen*.plist")
    window.tools.restoreHomeScreen(QUrl.fromLocalFile(layout))
    wait_until(lambda: iphone.home_screen == before, "the restored layout")


def test_photos_format_and_files_can_be_chosen_for_an_export(driver: Driver, home: Path) -> None:
    from backup_factory import app_files, create_backup

    create_backup(home / "iPhone Backups/saved", app_files())
    driver.click("refresh")
    driver.open("Data")
    driver.click("kind-whatsapp")
    driver.item("format").setProperty("currentIndex", 2)
    driver.click("withFiles")
    driver.click("export")
    wait_until(lambda: "Exported 3 records, 1 files" in driver.text("message"), "the export")
    assert list((home / "iPhone Exports").glob("saved whatsapp *.csv"))
    assert list((home / "iPhone Exports").rglob("a.jpg"))


def test_the_screen_is_shown_until_the_dialog_closes(
    driver: Driver, window: Window, iphone: SimulatedIPhone, home: Path
) -> None:
    def shown(color: str) -> bool:
        item = driver.item("screenImage")
        center = item.mapToScene(item.boundingRect().center()).toPoint()
        return driver.root.grabWindow().pixelColor(center) == QColor(color)

    iphone.values["ProductVersion"] = "16.7"
    iphone.screen = picture("red")
    driver.open("Tools")
    driver.click("showScreen")
    wait_until(lambda: shown("red"), "the screen")
    iphone.screen = picture("blue")
    wait_until(lambda: shown("blue"), "the change on the screen")
    driver.click("screenDialogAccept")
    wait_until(lambda: "Saved" in driver.text("message"), "the picture")
    (saved,) = (home / "iPhone Exports").glob("*screen*.png")
    assert saved.read_bytes() == iphone.screen
    wait_until(lambda: not window.tools.property("showingScreen"), "the end of the work")


def test_a_device_that_is_not_prepared_says_what_to_do(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.values["ProductVersion"] = "16.7"
    iphone.image_mounted = iphone.developer_mode = False
    driver.open("Tools")
    driver.click("showScreen")
    wait_until(lambda: "not prepared" in driver.text("message"), "the reason")
    driver.click("prepareScreen")
    driver.confirm()
    wait_until(lambda: "Privacy & Security" in driver.text("message"), "the next step")


def test_contacts_are_added_from_a_file(
    driver: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path
) -> None:
    file = tmp_path / "people.vcf"
    file.write_text("BEGIN:VCARD\nFN:Jane\nTEL:1\nEND:VCARD\n")
    driver.open("Tools")
    assert driver.item("addContacts").property("enabled")
    window.tools.addContacts(QUrl.fromLocalFile(file))
    wait_until(lambda: driver.text("message") == "Added 1 contact.", "the contact")
    assert len(iphone.contacts) == 2


def test_the_buttons_on_each_page_fit_in_the_smallest_window(driver: Driver) -> None:
    driver.root.setWidth(driver.root.minimumWidth())

    def outside() -> list[str]:
        return [
            str(item.property("text"))
            for item in driver.root.findChildren(QQuickItem)
            if item.metaObject().className().startswith("GlassButton")
            and item.isVisible()
            and item.mapToScene(QPointF(item.width(), 0)).x() > driver.root.width() - PANEL_MARGIN
        ]

    for page in (
        "Overview",
        "Backup",
        "Data",
        "Photos",
        "Apps",
        "Files",
        "Manage",
        "Blueprints",
        "Tools",
        "Move",
        "Update",
    ):
        driver.open(page)
        wait_until(lambda: not outside(), f"the buttons of {page} to fit")


def test_contacts_are_saved(driver: Driver, iphone: SimulatedIPhone, home: Path) -> None:
    entity = "com.apple.syncservices.RecordEntityName"
    iphone.contacts["1"] = {entity: "com.apple.contacts.Contact", "first name": "Jane"}
    driver.open("Tools")
    driver.click("saveContacts")
    wait_until(lambda: "Saved" in driver.text("message"), "the file")
    (saved,) = (home / "iPhone Exports").glob("*contacts*.vcf")
    assert "Jane" in saved.read_text(encoding="utf-8")


def test_apps_show_their_icons(driver: Driver, iphone: SimulatedIPhone) -> None:
    iphone.icons["com.example.notes"] = picture("red")
    iphone.apps["com.example.other"] = {"CFBundleDisplayName": "Other", "ApplicationType": "User"}
    driver.open("Apps")
    wait_until(lambda: driver.item("icon-com.example.notes").property("implicitWidth") > 0, "the icon")
    assert driver.item("icon-com.example.other").property("source").toString() == ""


def test_apps_are_listed_when_the_device_gives_no_icons(driver: Driver, iphone: SimulatedIPhone) -> None:
    del iphone.services["com.apple.springboardservices"]
    driver.open("Apps")
    wait_until(shows(driver, "Notes Example"), "the apps")


def test_an_app_from_the_store_is_downloaded_and_installed(
    driver: Driver, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = install_fake_ipatool(tmp_path / "bin", monkeypatch)
    driver.open("Apps")
    driver.wait_idle()
    driver.click("showStore")
    driver.fill("storeSearch", "notes")
    driver.click("searchStore")
    wait_until(shows(driver, "<b>Free</b>"), "the result as plain text")
    assert not driver.item("get-com.example.paid").property("enabled")
    driver.click("get-com.example.free")
    assert "download" not in calls.read_text(encoding="utf-8")
    driver.confirm()
    wait_until(shows(driver, "com.example.installed"), "the new app")
    assert "--purchase" in calls.read_text(encoding="utf-8")
    assert len(list((home / "iPhone Exports").glob("*.ipa"))) == 1

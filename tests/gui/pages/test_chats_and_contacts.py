# ABOUTME: Drives the pictures in chats, the cards of contacts and the export of one chat in the real window.
# ABOUTME: The backup on disk is encrypted, so each picture goes through the real decryption and the real decoder.
import io
import json
from pathlib import Path

import pytest
from backup_factory import BackupFile, app_files, changed, contacts_database, create_backup, sms_database
from driver import Driver, find_visual, shows, wait_until
from PIL import Image

from idevice_configurator.gui.window import Window

ADDRESS_BOOK = "Library/AddressBook/AddressBook"


def picture(color: str, size: tuple[int, int] = (800, 600)) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "JPEG")
    return data.getvalue()


@pytest.fixture
def data(driver: Driver, home: Path) -> Driver:
    photos = changed(contacts_database(), "CREATE TABLE ABThumbnailImage (record_id, format, data BLOB)")
    photos = changed(photos, "INSERT INTO ABThumbnailImage VALUES (1, 0, ?)", picture("green", (90, 90)))
    messages = changed(sms_database(), "UPDATE message SET text = ? WHERE ROWID = 3", "\ufffcDinner?")
    files = [file for file in app_files() if not file.path.endswith("dinner.jpg")]
    files += [
        BackupFile("MediaDomain", "Library/SMS/Attachments/ab/1/dinner.jpg", picture("red")),
        BackupFile("HomeDomain", "Library/SMS/sms.db", messages),
        BackupFile("HomeDomain", f"{ADDRESS_BOOK}.sqlitedb", contacts_database()),
        BackupFile("HomeDomain", f"{ADDRESS_BOOK}Images.sqlitedb", photos),
    ]
    create_backup(home / "iPhone Backups/saved", files, "secret")
    driver.click("refresh")
    driver.wait_idle()
    driver.open("Data")
    return driver


def accept_password(driver: Driver) -> None:
    driver.fill("passwordDialogField", "secret")
    driver.click("passwordDialogAccept")


def view(driver: Driver, kind: str) -> None:
    driver.click(f"kind-{kind}")
    driver.click("view")
    accept_password(driver)


def test_a_chat_shows_its_pictures_and_enlarges_them(data: Driver, window: Window) -> None:
    # Without a graphics card, a list that is higher than its panel is blank unless it has plain surfaces.
    data.root.setProperty("highContrast", True)
    view(data, "messages")
    wait_until(shows(data, "Dinner?"), "the message without the mark of the picture")
    assert window.viewer.property("groups") == ["Family", "Jana Nováková"]
    tile = data.item("picture-dinner.jpg")

    def center_is_red() -> bool:
        color = data.root.grabWindow().pixelColor(tile.mapToScene(tile.boundingRect().center()).toPoint())
        return color.red() > 200 and color.green() < 60

    wait_until(center_is_red, "the small picture")
    data.click("picture-dinner.jpg")
    wait_until(lambda: data.item("previewPicture").property("sourceSize").width() == 800, "the large picture")
    data.click("closePreview")
    wait_until(lambda: window.preview.property("shown") is False, "the end of the preview")


def test_a_picture_that_cannot_be_decoded_shows_an_icon(data: Driver, window: Window) -> None:
    view(data, "whatsapp")
    wait_until(lambda: window.viewer.property("groups") == ["Family", "Jana"], "the chats")
    data.click("group-1")
    icon = find_visual(data.item("picture-a.jpg"), "symbol")
    assert icon is not None
    name = "AppDomainGroup-group.net.whatsapp.WhatsApp.shared/Message/Media/1@s.whatsapp.net/a.jpg"
    known = window.viewer._pictures  # pyright: ignore[reportPrivateUsage]
    wait_until(lambda: name in known, "the end of the decoder")
    assert known[name] == ""
    assert icon.isVisible()


def test_contacts_have_cards(data: Driver, window: Window) -> None:
    view(data, "contacts")
    wait_until(lambda: window.viewer.property("count") == 2, "the contacts")
    wait_until(lambda: data.text("cardName") == "Example Ltd", "the first card")
    data.click("person-1")
    wait_until(lambda: data.text("cardName") == "Jana Nováková", "the other card")
    for text in ("+420444555666", "jana@example.com"):
        wait_until(shows(data, text), text)
    wait_until(lambda: data.item("portrait-Jana Nováková").property("implicitWidth") == 90, "the photo")
    data.fill("contactSearch", "example ltd")
    wait_until(lambda: data.text("cardName") == "Example Ltd", "the search")


def test_the_selected_chat_is_exported(data: Driver, home: Path) -> None:
    assert data.item("oneChat").property("enabled") is False
    view(data, "messages")
    data.click("group-1")
    data.click("oneChat")
    menu = data.item("format")
    menu.setProperty("currentIndex", menu.property("model").index("Data (JSON)"))
    data.click("export")
    accept_password(data)
    wait_until(lambda: "Exported 2 records" in data.text("message"), "the export")
    (file,) = (home / "iPhone Exports").glob("*.jsonl")
    assert {json.loads(line)["chat"] for line in file.read_text(encoding="utf-8").splitlines()} == {"Jana Nováková"}


def test_the_days_limit_an_export(data: Driver) -> None:
    data.fill("firstDay", "2001-02-31")
    data.click("export")
    accept_password(data)
    wait_until(lambda: "Write the days like" in data.text("message"), "the error")
    data.fill("firstDay", "2030-01-01")
    data.click("export")
    accept_password(data)
    wait_until(lambda: "No records match" in data.text("message"), "the empty export")
    data.click("kind-contacts")
    wait_until(lambda: not data.item("firstDay").isVisible(), "no days for contacts")


def test_the_keys_are_forgotten_with_the_records(data: Driver, window: Window, home: Path) -> None:
    create_backup(home / "iPhone Backups/zzz", app_files())
    data.click("refresh")
    data.wait_idle()
    view(data, "messages")
    wait_until(lambda: window.viewer.property("count") > 0, "the messages")
    assert window.viewer._opened is not None  # pyright: ignore[reportPrivateUsage]
    window.controller.selectBackup(1)
    assert window.viewer._opened is None  # pyright: ignore[reportPrivateUsage]
    assert window.viewer.property("count") == 0

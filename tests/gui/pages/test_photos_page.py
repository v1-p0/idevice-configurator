# ABOUTME: Drives the page Photos in the real window: months, thumbnails, filters, selection and copies.
# ABOUTME: Native file dialogs cannot be clicked, so the copies call the slot that the dialog calls.
import asyncio
import io
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

import photo_library
import pillow_heif  # pyright: ignore[reportMissingTypeStubs]
import pytest
from driver import Driver, find_visual, shows, wait_until
from PIL import Image
from PySide6.QtCore import QBuffer, QObject, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from simulator import SimulatedIPhone

from idevice_configurator.gui.window import Window


def picture(color: str) -> bytes:
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QBuffer()
    image.save(data, "JPG")  # pyright: ignore[reportArgumentType, reportCallIssue]
    return bytes(data.data().data())


@pytest.fixture
def page(driver: Driver, iphone: SimulatedIPhone) -> Driver:
    photo_library.fill(iphone.media, picture("red"))
    driver.open("Photos")
    wait_until(shows(driver, "December 2026"), "the photos")
    return driver


def shown(page: Driver, name: str) -> bool:
    return find_visual(page.root.contentItem(), f"photo-{name}") is not None


def click_with_shift(page: Driver, name: str) -> None:
    item = page.item(f"photo-{name}")
    center = item.mapToScene(item.boundingRect().center()).toPoint()
    QTest.mouseClick(page.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, center)


def test_the_photos_are_in_months_with_their_thumbnails(page: Driver) -> None:
    for title in ("December 2026", "November 2026", "July 2025"):
        assert shows(page, title)(), title
    assert page.text("photoCount") == "4 items"
    thumbnail = page.item("thumbnail-IMG_0004.HEIC")
    wait_until(lambda: thumbnail.property("implicitWidth") > 0 and thumbnail.opacity() == 1, "the thumbnail")
    color = page.root.grabWindow().pixelColor(thumbnail.mapToScene(thumbnail.boundingRect().center()).toPoint())
    assert color.red() > 200
    assert color.green() < 60


def test_a_filter_shows_one_kind_and_forgets_the_selection(page: Driver) -> None:
    page.click("photo-IMG_0001.JPG")
    wait_until(lambda: page.text("selected").startswith("1 selected"), "the selection")
    kinds = {"Videos": "IMG_0003.MOV", "Live Photos": "IMG_0004.HEIC", "Screenshots": "IMG_0002.PNG"}
    menu = page.item("photoKind")
    for kind, name in kinds.items():
        menu.setProperty("currentIndex", menu.property("model").index(kind))
        wait_until(lambda: page.text("photoCount") == "1 item", kind)
        wait_until(lambda name=name: shown(page, name), name)
    assert page.root.property("photos").property("selectedCount") == 0
    menu.setProperty("currentIndex", menu.property("model").index("Photos"))
    wait_until(lambda: page.text("photoCount") == "2 items", "the photos and the Live Photos")


def test_a_selection_is_copied_with_all_files(page: Driver, window: Window, tmp_path: Path) -> None:
    page.click("photo-IMG_0004.HEIC")
    wait_until(lambda: page.text("selected") == "1 selected, 15 B", "the selection")
    window.photos.copy(QUrl.fromLocalFile(tmp_path / "out"))
    wait_until(lambda: "Copied 3 files" in page.text("message"), "the copy")
    assert {path.name for path in (tmp_path / "out").iterdir()} == {"IMG_0004.HEIC", "IMG_0004.MOV", "IMG_0004.AAE"}
    window.photos.copy(QUrl.fromLocalFile(tmp_path / "out"))
    wait_until(lambda: "3 files were already there" in page.text("message"), "the second copy")


def test_shift_selects_a_range_and_a_month_is_selected_at_once(page: Driver, window: Window) -> None:
    page.click("photo-IMG_0004.HEIC")
    click_with_shift(page, "IMG_0002.PNG")
    wait_until(lambda: window.photos.property("selectedCount") == 3, "the range")
    page.click("clearSelection")
    wait_until(lambda: window.photos.property("selectedCount") == 0, "no selection")
    page.click("month-2026-12")
    wait_until(lambda: window.photos.property("selectedCount") == 2, "the month")
    page.click("month-2026-12")
    wait_until(lambda: window.photos.property("selectedCount") == 0, "the month again")


def test_a_photo_without_a_thumbnail_shows_an_icon(driver: Driver, iphone: SimulatedIPhone) -> None:
    photo_library.fill(iphone.media)
    driver.open("Photos")
    wait_until(lambda: shown(driver, "IMG_0003.MOV"), "the photos")
    icon = find_visual(driver.item("photo-IMG_0003.MOV"), "symbol")
    assert icon is not None
    assert icon.property("symbol") == "film"


def test_only_visible_photos_load_their_thumbnail(driver: Driver, window: Window, iphone: SimulatedIPhone) -> None:
    newest = datetime(2026, 12, 31)
    for number in range(400):
        taken = newest - timedelta(hours=number)
        photo_library.add(iphone.media, f"100APPLE/IMG_{number:04}.HEIC", taken, thumbnail=picture("blue"))
    driver.open("Photos")
    wait_until(lambda: shown(driver, "IMG_0000.HEIC"), "the photos")
    first = driver.item("thumbnail-IMG_0000.HEIC")
    wait_until(lambda: first.property("implicitWidth") > 0, "the first thumbnail")
    assert not shown(driver, "IMG_0399.HEIC")
    rows = driver.item("photoRows")
    rows.setProperty("contentY", rows.property("contentHeight"))
    rows.metaObject().invokeMethod(rows, "positionViewAtEnd")
    wait_until(lambda: shown(driver, "IMG_0399.HEIC"), "the last row")
    last = driver.item("thumbnail-IMG_0399.HEIC")
    wait_until(lambda: last.property("implicitWidth") > 0, "the last thumbnail")


def test_a_copy_can_be_cancelled(page: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path) -> None:
    # So large that the copy cannot end before the click. The file takes no space on the disk.
    os.truncate(iphone.media / "DCIM/101APPLE/IMG_0003.MOV", 2_000_000_000)
    page.click("photo-IMG_0003.MOV")
    wait_until(lambda: window.photos.property("selectedCount") == 1, "the selection")
    window.photos.copy(QUrl.fromLocalFile(tmp_path / "out"))
    wait_until((tmp_path / "out").exists, "the start of the copy")
    page.click("cancelCopy")
    wait_until(lambda: "Copy cancelled" in page.text("message"), "the cancellation")
    assert list((tmp_path / "out").iterdir()) == []


def test_another_device_starts_without_photos(page: Driver, window: Window) -> None:
    page.click("photo-IMG_0001.JPG")
    window.photos._clear()  # pyright: ignore[reportPrivateUsage]
    wait_until(lambda: not shown(page, "IMG_0001.JPG"), "the empty page")
    assert window.photos.property("selectedCount") == 0


def test_a_device_without_photos_says_so(driver: Driver) -> None:
    driver.open("Photos")
    wait_until(shows(driver, "There are no photos on this device."), "the empty state")


def double_click(page: Driver, name: str) -> None:
    item = page.item(f"photo-{name}")
    center = item.mapToScene(item.boundingRect().center()).toPoint()
    # Qt sends the first click of the two itself.
    QTest.mouseDClick(page.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)


def heic(color: str, size: tuple[int, int]) -> bytes:
    pillow_heif.register_heif_opener()  # pyright: ignore[reportUnknownMemberType]
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "HEIF")
    return data.getvalue()


def test_a_double_click_shows_the_whole_photo(page: Driver, window: Window, iphone: SimulatedIPhone) -> None:
    (iphone.media / "DCIM/101APPLE/IMG_0004.HEIC").write_bytes(heic("blue", (800, 600)))
    double_click(page, "IMG_0004.HEIC")
    wait_until(lambda: page.item("previewPicture").property("sourceSize").width() == 800, "the large picture")
    assert page.text("previewName") == "IMG_0004.HEIC"
    assert window.photos.property("selectedCount") == 0
    page.click("closePreview")
    wait_until(lambda: not page.item("previewPicture").isVisible(), "the end of the preview")
    double_click(page, "IMG_0004.HEIC")
    wait_until(lambda: page.item("previewPicture").property("sourceSize").width() == 800, "the preview again")
    QTest.keyClick(page.root, Qt.Key.Key_Escape)
    wait_until(lambda: window.preview.property("shown") is False, "the end of the preview")


def test_the_preview_of_an_edited_photo_has_the_edits(page: Driver, iphone: SimulatedIPhone) -> None:
    (iphone.media / "DCIM/101APPLE/IMG_0004.HEIC").write_bytes(heic("blue", (800, 600)))
    folder = iphone.media / "PhotoData/Mutations/DCIM/101APPLE/IMG_0004/Adjustments"
    folder.mkdir(parents=True)
    (folder / "FullSizeRender.jpg").write_bytes(picture("green"))
    double_click(page, "IMG_0004.HEIC")
    wait_until(lambda: not page.root.property("preview").property("loading"), "the large picture")
    wait_until(lambda: page.item("previewPicture").property("sourceSize").width() == 64, "the edited picture")


def test_a_video_and_a_damaged_photo_have_a_note(page: Driver, window: Window) -> None:
    double_click(page, "IMG_0003.MOV")
    wait_until(lambda: "This is a video" in page.text("previewNote"), "the note about the video")
    page.click("closePreview")
    wait_until(lambda: window.preview.property("shown") is False, "the end of the preview")
    double_click(page, "IMG_0001.JPG")
    wait_until(lambda: "cannot be shown" in page.text("previewNote"), "the note about the damage")
    assert page.item("previewPicture").property("sourceSize").width() == 64  # still the small picture


def test_a_photo_that_arrives_while_the_preview_closes_does_not_open_it_again(page: Driver, window: Window) -> None:
    arrived = threading.Event()

    async def read() -> bytes:
        while not arrived.is_set():
            await asyncio.sleep(0.001)
        return picture("blue")

    window.preview.show("IMG_0004.HEIC", "", read())
    popup = page.root.findChild(QObject, "preview")
    assert popup is not None
    wait_until(lambda: popup.property("opened") is True, "the preview")
    page.click("closePreview")
    wait_until(lambda: popup.property("opened") is False, "the start of the end")
    assert popup.property("visible") is True
    arrived.set()
    wait_until(lambda: window.preview.property("shown") is False, "the end of the preview")
    assert popup.property("visible") is False

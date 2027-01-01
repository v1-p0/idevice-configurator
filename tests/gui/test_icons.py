# ABOUTME: Checks the icons in the real window: they load, take the color of their text, and match the kind of a file.
# ABOUTME: It also checks the sidebar, and that a button without a visible text still has a name for a screen reader.
from pathlib import Path

import pytest
from driver import Driver, find_visual, wait_until
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtGui import QAccessible, QColor, QGuiApplication
from PySide6.QtQuick import QQuickItem
from simulator import SimulatedIPhone, SimulatedUsbmuxd

import idevice_configurator.gui

SOURCES = Path(idevice_configurator.gui.__file__).parent
PAGES = ("Overview", "Backup", "Data", "Photos", "Apps", "Files", "Manage", "Blueprints", "Tools")


def symbol(driver: Driver, name: str) -> QQuickItem:
    found = find_visual(driver.item(name), "symbol")
    assert found is not None, name
    return found


def colors(driver: Driver, item: QQuickItem) -> list[QColor]:
    corner = item.mapToScene(QPointF(0, 0)).toPoint()
    picture = driver.root.grabWindow()
    return [
        picture.pixelColor(corner + QPoint(x, y))
        for x in range(round(item.width()))
        for y in range(round(item.height()))
    ]


def is_close(one: QColor, other: QColor) -> bool:
    pairs = ((one.red(), other.red()), (one.green(), other.green()), (one.blue(), other.blue()))
    return all(abs(first - second) < 40 for first, second in pairs)


def test_each_page_has_an_icon_in_the_color_of_its_text(driver: Driver) -> None:
    for page in PAGES:
        icon = symbol(driver, f"page-{page}")
        assert icon.implicitWidth() > 0, page  # an image that did not load has no size
        text = QColor(driver.item(f"page-{page}").property("contentItem").property("color"))
        assert any(is_close(color, text) for color in colors(driver, icon)), page


def test_the_pages_are_in_the_sidebar_below_the_devices(iphone: SimulatedIPhone, driver: Driver) -> None:
    del iphone
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    content = driver.item("pages").mapToScene(QPointF(0, 0)).x()
    tops = [driver.item(f"page-{page}").mapToScene(QPointF(0, 0)).y() for page in PAGES]
    assert tops == sorted(set(tops))
    assert tops[0] > driver.item("devices").mapToScene(QPointF(0, driver.item("devices").height())).y()
    for page in PAGES:
        item = driver.item(f"page-{page}")
        assert item.mapToScene(QPointF(item.width(), 0)).x() < content


def test_many_devices_leave_the_pages_in_the_smallest_window(
    driver: Driver, usbmuxd: SimulatedUsbmuxd, tmp_path_factory: pytest.TempPathFactory
) -> None:
    driver.root.setHeight(driver.root.minimumHeight())
    for number in range(8):
        folder = tmp_path_factory.mktemp("device")
        usbmuxd.devices.append(SimulatedIPhone(folder, udid=f"00008110-000000000000000{number}"))
    driver.click("refresh")
    wait_until(lambda: driver.item("devices").property("count") == 8, "the devices")
    last = driver.item("wireless")
    wait_until(lambda: last.mapToScene(QPointF(0, last.height())).y() < driver.root.height() - 16, "the layout")
    wait_until(lambda: driver.item("devices").height() > 100, "the list")
    driver.open("Tools")


def test_a_button_with_only_an_icon_has_a_name(driver: Driver) -> None:
    button = driver.item("refresh")
    assert button.property("contentItem").property("text") == ""
    accessible = QAccessible.queryAccessibleInterface(button)
    assert accessible.text(QAccessible.Text.Name) == "Refresh"


def test_the_icon_of_a_file_shows_its_kind(iphone: SimulatedIPhone, driver: Driver) -> None:
    for name in ("IMG_1.HEIC", "clip.mov", "song.m4a", "report.pdf", "data.bin"):
        (iphone.media / name).write_bytes(b"x")
    (iphone.media / "DCIM").mkdir(exist_ok=True)
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    driver.open("Files")
    kinds = {
        "DCIM": "folder",
        "IMG_1.HEIC": "image",
        "clip.mov": "film",
        "song.m4a": "file-music",
        "report.pdf": "file-text",
        "data.bin": "file",
    }
    for name, kind in kinds.items():
        icon = symbol(driver, f"file-{name}")
        assert icon.property("symbol") == kind, name
        assert icon.implicitWidth() > 0, name


def test_the_window_has_an_icon(application: QGuiApplication) -> None:
    icon = application.windowIcon().pixmap(64, 64).toImage()
    assert not icon.isNull()
    assert icon.pixelColor(32, 32).alpha() == 255


def test_each_icon_file_is_used() -> None:
    """The Makefile lists the icons, so an unused one stays in the package unnoticed."""
    code = "".join(path.read_text(encoding="utf-8") for path in SOURCES.glob("*.qml"))
    unused = [path.stem for path in (SOURCES / "icons").glob("*.svg") if f'"{path.stem}"' not in code]
    assert unused == []


def test_the_logo_of_the_readme_is_the_icon_of_the_app() -> None:
    logo = Path(__file__).parents[2] / "assets" / "logo.svg"
    assert logo.read_bytes() == (SOURCES / "app-icon.svg").read_bytes()

# ABOUTME: Checks the parts of the page Overview that load later: the storage by type and the lock screen.
# ABOUTME: They are extras, so a device that does not give them must still show the rest without an error.
import pytest
from driver import Driver, shows, wait_until
from PySide6.QtCore import QBuffer
from PySide6.QtGui import QColor, QImage
from PySide6.QtQuick import QQuickItem
from simulator import SimulatedIPhone

from idevice_configurator.gui.window import Window


def picture(width: int, height: int, color: str) -> bytes:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QBuffer()
    image.save(data, "PNG")  # pyright: ignore[reportArgumentType, reportCallIssue]
    return bytes(data.data().data())


def part(driver: Driver, name: str) -> float:
    segment = driver.item(f"storage-{name}")
    parent = segment.parentItem()
    assert isinstance(parent, QQuickItem)
    return segment.width() / parent.width()


def test_the_storage_is_shown_by_type(driver: Driver) -> None:
    for text in ("Photos  40.0 GB", "Apps  2.0 GB", "Other  54.0 GB", "Free now  32.0 GB"):
        wait_until(shows(driver, text), text)
    for name, wanted in (("Photos", 40 / 128), ("Apps", 2 / 128), ("Other", 54 / 128)):
        wait_until(lambda name=name, wanted=wanted: abs(part(driver, name) - wanted) < 0.02, name)


def test_the_model_has_its_name_and_its_code(driver: Driver) -> None:
    assert driver.text("deviceDetails") == "iPhone 13, iOS 18.5"
    assert driver.item("modelCode").property("value") == "iPhone14,5"


def test_an_unknown_model_shows_its_code(iphone: SimulatedIPhone, window: Window) -> None:
    iphone.values["ProductType"] = "iPhone99,1"
    driver = Driver(window)
    wait_until(lambda: driver.text("deviceDetails") == "iPhone99,1, iOS 18.5", "the code")


def test_types_larger_than_the_used_space_do_not_make_a_negative_rest(iphone: SimulatedIPhone, window: Window) -> None:
    iphone.storage_types["PhotoUsage"] = 120_000_000_000
    driver = Driver(window)
    wait_until(shows(driver, "Other  0.0 GB"), "the storage")
    assert sum(part(driver, name) for name in ("Photos", "Apps", "Other")) <= 1.001


@pytest.mark.parametrize("size", [(1206, 2622), (750, 1334), (2048, 2732)])
def test_the_lock_screen_is_on_the_drawing_of_the_phone(
    iphone: SimulatedIPhone, window: Window, size: tuple[int, int]
) -> None:
    iphone.lock_screen = picture(*size, "red")
    driver = Driver(window)
    screen = driver.item("lockScreen")
    wait_until(lambda: screen.property("implicitWidth") > 0, "the picture")
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    middle = screen.mapToScene(screen.boundingRect().center()).toPoint()
    wait_until(lambda: driver.root.grabWindow().pixelColor(middle).green() < 30, "the red picture")
    assert driver.root.grabWindow().pixelColor(middle).red() > 220
    corner = screen.mapToScene(screen.boundingRect().topLeft()).toPoint()
    assert driver.root.grabWindow().pixelColor(corner).red() < 200  # the picture has round corners


@pytest.mark.parametrize("answer", [None, b"not a picture"])
def test_a_device_without_these_details_shows_the_rest(
    iphone: SimulatedIPhone, window: Window, answer: bytes | None
) -> None:
    iphone.lock_screen = answer
    iphone.storage_types = {}
    driver = Driver(window)
    wait_until(lambda: driver.text("free") == "32.0 GB", "the storage")
    wait_until(shows(driver, "Used  96.0 GB"), "the used space")
    wait_until(lambda: not window.overview.property("loading"), "the end of the work")
    assert driver.text("message") == ""
    assert window.overview.property("lockScreen") == ""


def test_the_details_do_not_block_the_other_actions(driver: Driver, window: Window) -> None:
    window.overview.load()
    assert window.overview.property("loading")
    assert driver.item("restart").property("enabled")


def test_the_page_fits_in_the_smallest_window_also_with_a_message(driver: Driver, window: Window) -> None:
    wait_until(shows(driver, "Photos  40.0 GB"), "the storage")
    driver.root.setWidth(driver.root.minimumWidth())
    driver.root.setHeight(driver.root.minimumHeight())
    window.controller.show("A message.")
    button = driver.item("restart")

    def fits() -> bool:
        message = driver.item("message")
        bottom = message.mapToScene(message.boundingRect().bottomLeft()).y()
        above = button.mapToScene(button.boundingRect().bottomLeft()).y()
        return message.isVisible() and above < bottom <= driver.root.height() - 16

    wait_until(fits, "the page to fit")

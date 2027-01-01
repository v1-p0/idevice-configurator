# ABOUTME: Checks the look of the window that a user can notice: light and dark mode, and readable text.
# ABOUTME: It also checks that the compiled glass shaders match their source files.
import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from driver import Driver, wait_until
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from simulator import SimulatedIPhone

import idevice_configurator.gui

SOURCES = Path(idevice_configurator.gui.__file__).parent


def luminance(color: QColor) -> float:
    def linear(value: float) -> float:
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(color.redF()) + 0.7152 * linear(color.greenF()) + 0.0722 * linear(color.blueF())


def contrast(one: QColor, other: QColor) -> float:
    dark, light = sorted((luminance(one), luminance(other)))
    return (light + 0.05) / (dark + 0.05)


@pytest.fixture
def desktop(application: QGuiApplication) -> Iterator[QGuiApplication]:
    before = application.palette()
    yield application
    application.setPalette(before)


@pytest.mark.parametrize("name", ["deviceName", "deviceDetails", "encryption"])
@pytest.mark.parametrize("base", ["white", "black"])
def test_text_is_readable_in_light_and_dark_mode(
    desktop: QGuiApplication, iphone: SimulatedIPhone, driver: Driver, base: str, name: str
) -> None:
    del iphone
    desktop.setPalette(QPalette(QColor(base)))
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    if name == "encryption":
        driver.open("Backup")
    text = QColor(driver.item(name).property("color"))
    assert (luminance(text) > 0.5) == (base == "black")
    # The top left corner of the label is free of letters, because a line box is taller than its letters.
    corner = driver.item(name).mapToScene(driver.item(name).boundingRect().topLeft()).toPoint()
    background = driver.root.grabWindow().pixelColor(corner)
    assert contrast(text, background) >= 4.5


@pytest.mark.parametrize("base", ["white", "black"])
def test_a_dangerous_action_is_readable(
    desktop: QGuiApplication, iphone: SimulatedIPhone, driver: Driver, base: str
) -> None:
    del iphone
    desktop.setPalette(QPalette(QColor(base)))
    wait_until(lambda: driver.text("deviceName") == "Test iPhone", "the device")
    driver.open("Manage")
    driver.wait_idle()
    button = driver.item("erase")
    wait_until(lambda: button.opacity() == 1, "the end of the animation")
    text = QColor(button.property("contentItem").property("color"))
    # Left of the text, inside of the button.
    inside = button.mapToScene(QPointF(10, button.height() / 2)).toPoint()
    assert contrast(text, driver.root.grabWindow().pixelColor(inside)) >= 4.5
    driver.click("erase")
    accept = driver.item("typedConfirmationAccept")
    assert contrast(QColor("white"), QColor(accept.property("main"))) >= 4.5


def test_the_compiled_shaders_match_their_sources() -> None:
    """`make shaders` writes the checksums when it compiles. Qt silently uses an old compiled shader."""
    recorded = [line.split() for line in (SOURCES / "shaders.sha256").read_text(encoding="utf-8").splitlines()]
    assert {name for _, name in recorded} == {path.name for path in SOURCES.glob("*.frag")}
    for checksum, name in recorded:
        assert hashlib.sha256((SOURCES / name).read_bytes()).hexdigest() == checksum, name
        assert (SOURCES / f"{name}.qsb").is_file()

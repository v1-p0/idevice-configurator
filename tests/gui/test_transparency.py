# ABOUTME: Checks the lists that pass under the bars of their panel, and the glass of menus.
# ABOUTME: A row under a bar must not take clicks, and each row must be able to leave the bars.
from pathlib import Path

import pytest
from backup_factory import app_files, create_backup
from driver import Driver, wait_until
from PySide6.QtCore import QObject, QPoint, QPointF, Qt
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from simulator import SimulatedIPhone

from idevice_configurator import blueprints, profiles
from idevice_configurator.gui.window import Window


def top(item: QQuickItem) -> float:
    return item.mapToScene(QPointF(0, 0)).y()


def bottom(item: QQuickItem) -> float:
    return top(item) + item.height()


@pytest.fixture
def files(iphone: SimulatedIPhone, driver: Driver) -> Driver:
    """The page with more files than its list can show."""
    for number in range(40):
        (iphone.media / f"file{number:02}").write_text("x")
    driver.open("Files")
    driver.click("loadFiles")
    wait_until(lambda: driver.item("fileList").property("count") >= 40, "the files")
    return driver


def test_a_list_starts_below_its_bar(files: Driver) -> None:
    first = files.item("fileList").property("model")[0]["name"]
    wait_until(lambda: top(files.item(f"file-{first}")) >= bottom(files.item("fileBar")) - 1, "the first row")
    assert top(files.item("fileList")) <= top(files.item("fileBar"))


def test_another_folder_starts_below_the_bar(iphone: SimulatedIPhone, files: Driver) -> None:
    folder = iphone.media / "Folder"
    folder.mkdir()
    for number in range(40):
        (folder / f"inside{number:02}").write_text("x")
    files.click("loadFiles")
    files.click("file-Folder")
    wait_until(lambda: files.text("folder") == "/Folder", "the folder")
    files.item("fileList").setProperty("contentY", 500)
    files.click("parentFolder")
    wait_until(lambda: files.text("folder") == "/", "the way back")
    first = files.item("fileList").property("model")[0]["name"]
    wait_until(lambda: top(files.item(f"file-{first}")) >= bottom(files.item("fileBar")) - 1, "the first row")


def test_a_row_under_the_bar_takes_no_clicks(iphone: SimulatedIPhone, files: Driver) -> None:
    # The delete button of a row goes to a place in the bar that has no button.
    rows = files.item("fileList")
    button = files.item("delete-file05")
    bar = files.item("fileBar")
    wanted = top(bar) + 4
    rows.setProperty("contentY", rows.property("contentY") + top(button) + button.height() / 2 - wanted)
    wait_until(lambda: abs(top(button) + button.height() / 2 - wanted) < 1, "the row under the bar")
    spot = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()
    QTest.mouseClick(files.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
    confirmation = files.root.findChild(QObject, "confirmation")
    assert confirmation is not None
    assert confirmation.property("visible") is False
    right = button.mapToScene(QPointF(button.width(), 0)).x()
    assert right > rows.mapToScene(QPointF(rows.width(), 0)).x() - 30
    # The same button takes the click when it is not under the bar.
    rows.setProperty("contentY", rows.property("contentY") - 150)
    files.click("delete-file05")
    wait_until(lambda: bool(confirmation.property("visible")), "the confirmation")
    files.click("confirmationCancel")
    assert (iphone.media / "file05").exists()


def test_the_last_row_can_leave_the_lower_bar(driver: Driver, tmp_path: Path) -> None:
    blueprints.create("class")
    for number in range(20):
        file = tmp_path / f"Profile {number:02}.mobileconfig"
        file.write_bytes(profiles.restrictions(["allowCamera"], []))
        blueprints.add("class", file)
    driver.open("Blueprints")
    driver.wait_idle()
    driver.root.property("blueprints").load()
    rows = driver.item("blueprintFiles")
    wait_until(lambda: rows.property("count") == 20, "the profiles")
    assert bottom(rows) >= bottom(driver.item("blueprintActions")) - 1
    middle = rows.mapToScene(rows.boundingRect().center())

    def at_end() -> bool:
        QTest.wheelEvent(driver.root, middle, QPoint(0, -240))
        return bool(rows.property("atYEnd"))

    wait_until(at_end, "the end of the list")
    last = driver.item(f"remove-{rows.property('model')[-1]['name']}")
    wait_until(lambda: bottom(last) <= top(driver.item("blueprintActions")) + 1, "the last row above the lower bar")


def test_another_chat_and_a_search_start_below_the_bar(window: Window, driver: Driver) -> None:
    records = [{"chat": chat, "sender": "me", "text": "word " * 60} for chat in ("One", "Two") for _ in range(30)]
    window.viewer._show(records)  # pyright: ignore[reportPrivateUsage]
    driver.open("Data")
    entries = driver.item("entries")

    def at_start() -> bool:
        return abs(entries.property("contentY") - entries.property("originY") + driver.item("recordBar").height()) < 1

    wait_until(at_start, "the first chat")
    for change in (lambda: driver.click("group-1"), lambda: driver.fill("recordSearch", "word")):
        entries.setProperty("contentY", 900)
        change()
        wait_until(at_start, "the first entry")


def test_the_list_of_a_menu_is_glass(home: Path, driver: Driver) -> None:
    create_backup(home / "iPhone Backups/saved", app_files())
    driver.click("refresh")
    driver.open("Data")
    driver.click("format")
    glass = driver.item("formatGlass")
    wait_until(glass.isVisible, "the list of the menu")
    assert "MenuGlass" in glass.metaObject().className()

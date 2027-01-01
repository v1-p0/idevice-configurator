# ABOUTME: Finds, reads and clicks the items of the real desktop window for the GUI tests.
# ABOUTME: Qt draws off screen, so the tests need no display.
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import cast

from PySide6.QtCore import QCoreApplication, QMimeData, QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

from idevice_configurator.gui.window import Window


def wait_until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        # Not QTest.qWait: it keeps the interpreter lock, which starves the device thread and the simulator.
        QCoreApplication.processEvents()
        time.sleep(0.005)


def visible_texts(item: QQuickItem) -> Iterator[str]:
    """The texts of all labels below `item`. List entries are only in the tree of visual items."""
    if item.metaObject().indexOfProperty("textFormat") >= 0:
        yield str(item.property("text"))
    for child in item.childItems():
        yield from visible_texts(child)


def find_visual(item: QQuickItem, name: str) -> QQuickItem | None:
    """Entries of a list or a Repeater are only in the tree of visual items."""
    if item.objectName() == name:
        return item
    return next((found for child in item.childItems() if (found := find_visual(child, name))), None)


def shows(driver: Driver, text: str) -> Callable[[], bool]:
    return lambda: text in visible_texts(driver.root.contentItem())


class Driver:
    def __init__(self, window: Window) -> None:
        self.root = cast(QQuickWindow, window.root)

    def _find(self, name: str) -> QObject | None:
        return self.root.findChild(QObject, name) or find_visual(self.root.contentItem(), name)

    def item(self, name: str) -> QQuickItem:
        # Qt creates the entries of a list after the list has its data.
        wait_until(lambda: self._find(name) is not None, f"{name} to exist")
        found = self._find(name)
        assert isinstance(found, QQuickItem), name
        return found

    def text(self, name: str) -> str:
        return str(self.item(name).property("text"))

    def _center(self, item: QQuickItem) -> QPoint:
        center = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        return QPoint(round(center.x()), round(center.y()))

    def popup_moves(self) -> bool:
        """A dialog that opens or closes takes the clicks for the items below it."""
        overlays = [item for item in self.root.contentItem().childItems() if "Overlay" in item.metaObject().className()]
        items = [item for overlay in overlays for item in overlay.childItems() if item.isVisible()]
        # A dialog is no longer `opened` as soon as it starts to close. Its opacity changes only later.
        dialogs = [item.parent() for item in items]
        closing = any(dialog is not None and dialog.property("opened") is False for dialog in dialogs)
        return closing or any(item.opacity() < 1 for item in items)

    def click(self, name: str) -> None:
        wait_until(lambda: bool(self.item(name).property("enabled")), f"{name} to be enabled")
        positions: list[QPoint] = []

        def at_rest() -> bool:
            """Qt lays out a new page after the click that opens it, and a search replaces the entries of a list."""
            item = self.item(name)
            positions.append(self._center(item))
            inside = self.root.contentItem().boundingRect().contains(QPointF(positions[-1]))
            return inside and item.isVisible() and not self.popup_moves() and positions[-3:] == [positions[-1]] * 3

        wait_until(at_rest, f"{name} to be in the window")
        QTest.mouseClick(self.root, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, positions[-1])

    def open(self, page: str) -> None:
        self.click(f"page-{page}")
        wait_until(lambda: bool(self.item(f"page-{page}").property("highlighted")), f"the page {page}")

    def type(self, name: str, text: str) -> None:
        """Type into a field. Only letters and spaces."""
        field = self.item(name)
        wait_until(lambda: bool(field.property("enabled")), f"{name} to be enabled")
        field.forceActiveFocus()
        for character in text:
            QTest.keyClick(self.root, Qt.Key(ord(character.upper())))

    def type_at_once(self, dialog: str, text: str) -> None:
        """Type while the dialog still grows, without a click in a field. Only letters and spaces."""
        popup = self.root.findChild(QObject, dialog)
        assert popup is not None, dialog
        wait_until(lambda: bool(popup.property("visible")), f"{dialog} to open")
        for character in text:
            QTest.keyClick(self.root, Qt.Key(ord(character.upper())))
        wait_until(lambda: bool(popup.property("opened")), f"{dialog} to be at rest")

    def fill(self, name: str, text: str) -> None:
        """Replace the text of a field, with any characters."""
        field = self.item(name)
        wait_until(lambda: field.isVisible() and bool(field.property("enabled")), f"{name} to be enabled")
        field.setProperty("text", text)

    def wait_idle(self) -> None:
        controller = cast(QObject, self.root.property("controller"))
        wait_until(lambda: not controller.property("busy"), "the end of the work")

    def confirm(self) -> None:
        """Accept the confirmation dialog, once it is open."""
        accept = self.item("confirmationAccept")
        wait_until(lambda: accept.isVisible(), "the confirmation")
        self.click("confirmationAccept")


def drop(driver: Driver, name: str, *files: Path) -> None:
    """What the desktop does when the user drops files on an item."""
    wait_until(lambda: not driver.popup_moves(), "the end of a dialog")
    item, data = driver.item(name), QMimeData()
    data.setUrls([QUrl.fromLocalFile(file) for file in files])
    place = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    how = (Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QCoreApplication.sendEvent(driver.root, QDragEnterEvent(place, *how))
    QCoreApplication.sendEvent(driver.root, QDropEvent(place, *how))

# ABOUTME: The state of the large preview, which the pages Photos and Data share.
# ABOUTME: It shows the small picture at once, and the large one when it is read and decoded.
from collections.abc import Coroutine
from concurrent.futures import CancelledError, Future
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from idevice_configurator.errors import REPORTED, describe
from idevice_configurator.gui.controller import Controller
from idevice_configurator.gui.features import image_url

EDGE = 2560


class Preview(QObject):
    changed = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._controller = controller
        self._name = ""
        self._picture = ""
        self._note = ""
        self._facts = ""
        self._work: Future[bytes] | None = None

    name = Property(str, lambda self: self._name, notify=changed)
    shown = Property(bool, lambda self: self._name != "", notify=changed)
    picture = Property(str, lambda self: self._picture, notify=changed)
    note = Property(str, lambda self: self._note, notify=changed)
    facts = Property(str, lambda self: self._facts, notify=changed)
    loading = Property(bool, lambda self: self._work is not None, notify=changed)

    def show(
        self, name: str, small: str, work: Coroutine[Any, Any, bytes] | None, note: str = "", facts: str = ""
    ) -> None:
        """Show the picture `small`, and then the one that `work` gives."""
        self.stop()
        self._name, self._picture, self._note, self._facts = name, small, note, facts
        if work is not None:
            self._work = self._controller.run(work, self._end)
        self.changed.emit()

    def _end(self, future: Future[bytes]) -> None:
        if future is not self._work:  # closed, or another picture is shown
            return
        self._work = None
        try:
            self._picture = image_url(future.result())
        except CancelledError:
            pass
        except REPORTED as error:
            self._note = describe(error)
        self.changed.emit()

    @Slot()
    def stop(self) -> None:
        """Read no more. A picture that arrives while the preview closes would open it again."""
        if self._work is not None:
            work, self._work = self._work, None
            self._controller.stop(work)

    @Slot()
    def close(self) -> None:
        self.stop()
        self._name = self._picture = self._note = self._facts = ""
        self.changed.emit()

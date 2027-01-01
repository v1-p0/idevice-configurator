# ABOUTME: The details of the page Overview that need some seconds: the storage by type and the lock screen.
# ABOUTME: They load after the device, beside other work. They are extras, so their errors are not shown.
import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import Future
from contextlib import suppress
from typing import Any

from PySide6.QtCore import Property, QBuffer, QRectF, Qt, Signal, Slot
from PySide6.QtGui import QImage, QPainter, QPainterPath

from idevice_configurator import device, device_tools
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED
from idevice_configurator.gui.controller import Controller
from idevice_configurator.gui.features import Feature, image_url

# Four times the size of the screen in the drawing of the phone, for sharp pictures on dense displays.
SCREEN_WIDTH, SCREEN_HEIGHT, SCREEN_RADIUS = 138, 298, 30


def screen_picture(content: bytes) -> bytes:
    """The middle of a picture in the shape of the screen, as a small PNG with round corners. Empty if it is damaged."""
    image = QImage.fromData(content)
    if image.isNull():
        return b""
    size = QRectF(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT)
    scaled = image.scaled(
        size.size().toSize(),
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    result = QImage(SCREEN_WIDTH, SCREEN_HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(size, SCREEN_RADIUS, SCREEN_RADIUS)
    painter.setClipPath(shape)
    painter.drawImage((SCREEN_WIDTH - scaled.width()) // 2, (SCREEN_HEIGHT - scaled.height()) // 2, scaled)
    painter.end()
    data = QBuffer()
    result.save(data, "PNG")  # pyright: ignore[reportArgumentType, reportCallIssue]
    return bytes(data.data().data())


async def read_storage(target: Target) -> dict[str, int]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        return await device_tools.storage_types(lockdown)


async def read_lock_screen(target: Target) -> str:
    async with device.connect(target.udid, host=target.host) as lockdown:
        content = await device_tools.lock_screen(lockdown)
    return image_url(await asyncio.to_thread(screen_picture, content)) if content else ""


class Overview(Feature):
    changed = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._types: dict[str, int] = {}
        self._screen = ""
        self._ready = False
        self._work: list[Future[Any]] = []

    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    types = Property("QVariantMap", lambda self: self._types, notify=changed)  # pyright: ignore[reportArgumentType]
    lockScreen = Property(str, lambda self: self._screen, notify=changed)
    loading = Property(bool, lambda self: bool(self._work), notify=changed)

    def _follow_device(self) -> None:
        super()._follow_device()
        # The controller reads the device again after each change, for example of its name.
        ready = bool(self._controller.device)
        if ready and not self._ready:
            self.load()
        self._ready = ready

    def _clear(self) -> None:
        self.stop()
        self._types, self._screen = {}, ""
        self.changed.emit()

    def stop(self) -> None:
        work, self._work = self._work, []
        for future in work:
            self._controller.stop(future)

    @Slot()
    def load(self) -> None:
        def show_storage(types: dict[str, int]) -> None:
            self._types = types

        def show_screen(picture: str) -> None:
            self._screen = picture

        self.stop()
        target = self._controller.address(str(self._controller.udid))
        self._start(read_lock_screen(target), show_screen)
        self._start(read_storage(target), show_storage)
        self.changed.emit()

    def _start[T](self, work: Coroutine[Any, Any, T], show: Callable[[T], None]) -> None:
        def end(future: Future[T]) -> None:
            if future not in self._work:  # stopped, or for another device
                return
            self._work.remove(future)
            with suppress(*REPORTED):
                show(future.result())
            self.changed.emit()

        self._work.append(self._controller.run(work, end))

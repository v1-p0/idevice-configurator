# ABOUTME: The technical information: a live panel for the connection and the running work, and a list of all details.
# ABOUTME: It measures only while the user has it switched on, and it only reads.
import asyncio
import time
from collections import Counter, deque
from collections.abc import Callable, Coroutine
from concurrent.futures import Future
from contextlib import aclosing
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from pymobiledevice3.exceptions import ConnectionFailedToUsbmuxdError
from PySide6.QtCore import Property, Qt, QTimer, Signal, Slot, qVersion
from PySide6.QtGui import QGuiApplication

from idevice_configurator import details, device, hardware, schedule, traffic
from idevice_configurator.details import Detail
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED, describe
from idevice_configurator.gui.controller import Controller
from idevice_configurator.gui.features import Feature
from idevice_configurator.traffic import amount, duration

TICK_MS = 500
ASK_SECONDS = 5
SPEED_SECONDS = 5
ACTIONS = 100
BATTERY_SECONDS = 10  # iOS measures again about every 20 seconds
RETRY_SECONDS = 10
# The page Overview shows these values already, or they are too long for a short line.
SHOWN = ("DeviceName", "ProductType", "SerialNumber", "UniqueDeviceID")
LONG = 40
NOT_NOW = "The device is not read now. A second connection by Wi-Fi can stop the running work."


async def read_device(target: Target) -> list[Detail]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        return [*await details.device(lockdown), *await hardware.read(lockdown)]


async def follow_battery(target: Target, show: Callable[[list[Detail]], None]) -> None:
    async with (
        device.connect(target.udid, host=target.host) as lockdown,
        aclosing(hardware.watch_battery(lockdown)) as measured,
    ):
        async for found in measured:
            show(found)
            await asyncio.sleep(BATTERY_SECONDS)


def read_backup(directory: Path) -> list[Detail]:
    timer = [Detail("Schedule", name, name, value) for name, value in schedule.state().items()]
    return [*details.backup(directory), *timer]


async def read_usbmuxd() -> list[Detail]:
    try:
        state = f"running, attached devices: {len(await device.attached_udids())}"
    except ConnectionFailedToUsbmuxdError:
        state = "not running"
    return [Detail("App", "usbmuxd", "usbmuxd", state)]


class NerdStats(Feature):
    changed = Signal()
    ticked = Signal()
    factsChanged = Signal()
    _measured = Signal(str, object)

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._details: list[Detail] = []
        self._problem = ""
        self._work: list[Future[Any]] = []
        self._question: Future[float | None] | None = None
        self._asked = 0.0
        self._response: float | None = None
        self._since: float | None = None  # when the selected device answered for the first time
        self._lost: Counter[str] = Counter()
        self._action = ""
        self._action_start = 0.0
        self._action_bytes = 0
        self._samples: deque[tuple[float, int]] = deque()
        self._actions: deque[tuple[datetime, str, str]] = deque(maxlen=ACTIONS)
        self._overview = False  # the page Overview is open
        self._facts: list[Detail] = []
        self._battery: list[Detail] = []
        self._backup_page = False  # the page Backup is open
        self._backup: list[Detail] = []
        self._backup_work: Future[list[Detail]] | None = None
        self._facts_work: Future[list[Detail]] | None = None
        self._battery_work: Future[None] | None = None
        self._next_facts = self._next_battery = 0.0
        self._measured.connect(self._show_battery, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        controller.workStarted.connect(self._start_action)
        controller.workEnded.connect(self._end_action)
        controller.workEnded.connect(self._read_backup)
        controller.changed.connect(self._follow_connection)
        if controller.nerd_stats:
            self._timer.start()

    shown = Property(bool, lambda self: self._controller.nerd_stats, notify=changed)
    running = Property(bool, lambda self: self._timer.isActive(), notify=changed)
    loading = Property(bool, lambda self: bool(self._work), notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    details = Property(list, lambda self: [asdict(detail) for detail in self._details], notify=changed)
    # The stubs accept only a Python type, but QML needs the Qt type to read the keys.
    facts = Property("QVariantMap", lambda self: self._describe_facts(), notify=factsChanged)  # pyright: ignore[reportArgumentType]
    connection = Property(str, lambda self: self._describe_connection(), notify=ticked)
    address = Property(str, lambda self: self._address(), notify=ticked)
    work = Property(str, lambda self: self._describe_work(), notify=ticked)

    @Slot(bool)
    def show(self, shown: bool) -> None:
        self._controller.nerd_stats = shown
        if shown:
            self._samples.clear()
            self._timer.start()
            self._tick()
            self._read_backup()
        else:
            self._timer.stop()
            self._follow_page()
        self.changed.emit()

    def stop(self) -> None:
        self._timer.stop()
        self._stop_reading()
        self._stop_facts()

    def _stop_reading(self) -> None:
        work, self._work = self._work, []
        for future in work:
            self._controller.stop(future)

    def _clear(self) -> None:
        self._stop_reading()
        self._stop_facts()
        self._facts, self._battery, self._backup = [], [], []
        self._next_facts = self._next_battery = 0.0
        self.factsChanged.emit()
        self._details, self._problem = [], ""
        self._since = self._response = None
        self.changed.emit()

    # the live panel

    def _follow_connection(self) -> None:
        """Runs after `_follow_device`, so the time here belongs to the selected device."""
        udid = str(self._controller.udid)
        if self._controller.asleep and self._since is not None:
            self._lost[udid] += 1
            self._since = self._response = None
        elif self._controller.device and not self._controller.asleep and self._since is None:
            self._since = time.monotonic()
        self.ticked.emit()

    def _follow_device(self) -> None:
        if self._since is not None and self._shown_udid not in self._controller.property("udids"):
            self._lost[self._shown_udid] += 1
        super()._follow_device()

    def _tick(self) -> None:
        now = time.monotonic()
        self._samples.append((now, traffic.total.bytes))
        while now - self._samples[0][0] > SPEED_SECONDS:
            self._samples.popleft()
        # The question is never cancelled: that would close the connection that other work shares.
        if self._since is not None and self._question is None and now - self._asked >= ASK_SECONDS:
            self._asked = now
            udid = str(self._controller.udid)
            question = device.response_time(self._controller.address(udid))
            self._question = self._controller.run(question, lambda future: self._show_response(udid, future))
        self._follow_page()
        self.ticked.emit()

    def _show_response(self, udid: str, future: Future[float | None]) -> None:
        self._question = None
        if udid != self._controller.udid:
            return
        failed = future.cancelled() or isinstance(future.exception(), REPORTED)
        self._response = None if failed else future.result()
        self.ticked.emit()

    def _address(self) -> str:
        return self._controller.address(str(self._controller.udid)).host or ""

    def _describe_connection(self) -> str:
        if self._since is None:
            return "Not connected"
        parts = ["Wi-Fi" if self._controller.wireless else "Cable"]
        if self._response is not None:
            time_ms = self._response * 1000
            parts.append(f"{time_ms:.1f} ms" if time_ms < 10 else f"{time_ms:.0f} ms")
        parts.append(duration(time.monotonic() - self._since))
        if self._controller.wireless:
            parts.append(self._controller.awake_state)
        parts.append(f"{self._lost[str(self._controller.udid)]} lost")
        return " · ".join(parts)

    def _describe_work(self) -> str:
        if not self._action:
            return "No running work"
        (first, before), (last, after) = self._samples[0], self._samples[-1]
        speed = (after - before) / (last - first) if last > first else 0
        moved = traffic.total.bytes - self._action_bytes
        took = duration(time.monotonic() - self._action_start)
        return f"{self._action.partition('.')[0]} · {speed / 1e6:.1f} MB/s · {amount(moved)} · {took}"

    def _start_action(self, message: str) -> None:
        self._action, self._action_start, self._action_bytes = message, time.monotonic(), traffic.total.bytes
        self._samples.clear()
        self._samples.append((self._action_start, self._action_bytes))
        self.ticked.emit()

    def _end_action(self, end: str) -> None:
        took = duration(time.monotonic() - self._action_start)
        moved = traffic.total.bytes - self._action_bytes
        self._actions.appendleft((datetime.now(), self._action, f"{end}, {took}, {amount(moved)}"))
        self._action = ""
        self.ticked.emit()

    # the lines on the page Overview

    @Slot(bool)
    def watchOverview(self, visible: bool) -> None:
        self._overview = visible
        self._follow_page()

    @Slot(bool)
    def watchBackup(self, visible: bool) -> None:
        self._backup_page = visible
        self._read_backup()

    def _read_backup(self) -> None:
        """Read the files of the backup. The page opens, or an action ended that can have changed them."""

        def end(future: Future[list[Detail]]) -> None:
            if future is not self._backup_work:  # for another device
                return
            self._backup_work = None
            self._backup = future.result()
            self.factsChanged.emit()

        udid = str(self._controller.udid)
        if self._controller.nerd_stats and self._backup_page and udid and self._backup_work is None:
            directory = Path(str(self._controller.directory)) / udid
            self._backup_work = self._controller.run(asyncio.to_thread(read_backup, directory), end)

    def _follow_page(self) -> None:
        """Read what the open page shows. The timer calls this too, so a lost connection starts again."""
        controller, udid, now = self._controller, str(self._controller.udid), time.monotonic()
        wanted = bool(controller.nerd_stats) and self._overview and self._since is not None
        # When a second connection by Wi-Fi closes, iOS can end running work.
        safe = not controller.wireless or device.is_shared(udid)
        if not (wanted and safe):
            self._stop_battery()
        elif self._battery_work is None and now >= self._next_battery:
            show = self._measured.emit
            work = follow_battery(controller.address(udid), lambda found: show(udid, found))
            self._battery_work = controller.run(work, self._end_battery)
        if not wanted or self._facts or self._facts_work is not None or now < self._next_facts:
            return
        if safe or not controller.busy:
            self._facts_work = controller.run(read_device(controller.address(udid)), self._show_facts)

    @property
    def measures_battery(self) -> bool:
        return self._battery_work is not None

    def _stop_battery(self) -> None:
        work, self._battery_work = self._battery_work, None
        if work is not None:
            self._controller.stop(work)

    def _stop_facts(self) -> None:
        self._stop_battery()
        for work in (self._facts_work, self._backup_work):
            if work is not None:
                self._controller.stop(work)
        self._facts_work = self._backup_work = None

    def _end_battery(self, future: Future[None]) -> None:
        if future is self._battery_work:  # not stopped, so the device did not answer
            future.exception()
            self._battery_work = None
            self._next_battery = time.monotonic() + RETRY_SECONDS

    @Slot(str, object)
    def _show_battery(self, udid: str, found: list[Detail]) -> None:
        if udid == self._controller.udid:
            self._battery = found
            self.factsChanged.emit()

    def _show_facts(self, future: Future[list[Detail]]) -> None:
        if future is not self._facts_work:  # stopped, or for another device
            return
        self._facts_work = None
        try:
            self._facts = details.in_order(future.result())
        except REPORTED:  # an extra, so the page shows no error
            self._next_facts = time.monotonic() + RETRY_SECONDS
        self.factsChanged.emit()

    def _describe_facts(self) -> dict[str, list[dict[str, Any]]]:
        def rows(*groups: str) -> list[dict[str, Any]]:
            """The values with a name that people know."""
            return [
                asdict(detail)
                for detail in self._facts
                if detail.group in groups
                and detail.name != detail.key
                and detail.key not in SHOWN
                and detail.value != "empty"
                and len(detail.value) <= LONG
            ]

        return {
            "battery": [asdict(detail) for detail in self._battery],
            "backup": [asdict(detail) for detail in self._backup if detail.group == "Backup"],
            "schedule": [asdict(detail) for detail in self._backup if detail.group == "Schedule"],
            "storage": rows("Storage"),
            "display": rows("Display"),
            "parts": rows("Parts"),
            "system": rows("Device", "Radio", "Security"),
        }

    # the list of all details

    @Slot()
    def load(self) -> None:
        self._stop_reading()
        self._problem = ""
        self._details = [*details.versions(), Detail("App", "Qt", "Qt", qVersion() or ""), *self._describe_actions()]
        self._read(read_usbmuxd())
        udid = str(self._controller.udid)
        if self._since is not None:
            target = self._controller.address(udid)
            self._add(self._connection_details(target))
            directory = Path(str(self._controller.directory)) / udid
            self._read(asyncio.to_thread(details.backup, directory))
            if self._controller.wireless and self._controller.busy and not device.is_shared(udid):
                self._problem = NOT_NOW
            else:
                self._read(read_device(target))
        self._add([])
        self.changed.emit()

    def _connection_details(self, target: Target) -> list[Detail]:
        found = [
            Detail("Connection", "Type", "Type", "Wi-Fi" if self._controller.wireless else "Cable"),
            Detail("Connection", "Address", "Address", target.host or "", private=True),
            Detail("Connection", "Lost connections", "Lost connections", str(self._lost[target.udid])),
        ]
        if self._controller.wireless:
            name = "If the device is locked"
            found.append(Detail("Connection", name, name, self._controller.awake_state))
        supervised = "Yes" if self._controller.property("device")["supervised"] else "No"
        found.append(Detail("Security", "Supervised", "Supervised", supervised))
        return [detail for detail in found if detail.value]

    def _describe_actions(self) -> list[Detail]:
        return [
            Detail("Recent actions", f"{when:%H:%M:%S}", f"action {when.isoformat()}", f"{message} {end}")
            for when, message, end in self._actions
        ]

    def _add(self, found: list[Detail]) -> None:
        self._details = details.in_order(self._details + found)

    def _read(self, work: Coroutine[Any, Any, list[Detail]]) -> None:
        def end(future: Future[list[Detail]]) -> None:
            if future not in self._work:  # stopped, or for another device
                return
            self._work.remove(future)
            try:
                self._add(future.result())
            except REPORTED as error:
                self._problem = describe(error)
            self.changed.emit()

        self._work.append(self._controller.run(work, end))

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot(bool)
    def copyAll(self, with_private: bool) -> None:
        lines: list[str] = []
        group = ""
        for detail in self._details:
            if detail.private and not with_private:
                continue
            if detail.group != group:
                group = detail.group
                lines += ["", group] if lines else [group]
            raw = f" ({detail.key})" if detail.key != detail.name and group != "Recent actions" else ""
            lines.append(f"  {detail.name}{raw}: {detail.value}")
        QGuiApplication.clipboard().setText("\n".join(lines))

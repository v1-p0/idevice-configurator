# ABOUTME: The state and actions of the page for blueprints: their files, and applying one to one or all devices.
# ABOUTME: The profile editor changes the profiles in a blueprint. The page to manage a device has the identity.
import asyncio
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, QUrl, Signal, Slot

from idevice_configurator import blueprints, device, device_tools, editor, envelope, exports, identity, signing
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED, SupervisorError, describe
from idevice_configurator.gui.controller import Controller, new_export
from idevice_configurator.gui.manage import Manage
from idevice_configurator.gui.profile_editor import ProfileEditor

KIND_NAMES = {"app": "App", "home screen": "Home screen", "wallpaper": "Wallpaper", "profile": "Profile"}
SIGNED = "The profile is signed. The signature was not checked. If you save it, the signature is removed."


async def apply(targets: list[Target], name: str, supervisor_name: str, report: Callable[[str], None]) -> int:
    """Apply the blueprint to one device after the other. A problem with one does not stop the others."""
    if not targets:
        raise SupervisorError("No device is selected.")
    supervisor = identity.load(supervisor_name) if supervisor_name else None
    blueprints.check(name, supervisor)
    failed: list[str] = []
    for number, target in enumerate(targets, start=1):
        place = f"Device {number} of {len(targets)}: " if len(targets) > 1 else ""

        def report_step(step: str, place: str = place) -> None:
            report(place + step)

        try:
            async with device.connect(target.udid, host=target.host) as lockdown:
                await blueprints.apply(lockdown, name, supervisor, report_step)
        except REPORTED as error:
            failed.append(f"…{target.udid[-6:]}: {describe(error)}")
    if failed:
        raise SupervisorError("\n".join([f"{len(failed)} of {len(targets)} devices are not complete.", *failed]))
    return len(targets)


def describe_file(path: Path) -> str:
    entry = path.stat()
    return f"{entry.st_size:,} bytes · {datetime.fromtimestamp(entry.st_mtime):%Y-%m-%d %H:%M:%S}"


def add_files(name: str, files: list[Path]) -> None:
    for file in files:
        blueprints.add(name, file)


async def add_home_screen(target: Target, name: str) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        content = await device_tools.save_home_screen(lockdown)
    await asyncio.to_thread(blueprints.add_home_screen, name, content)


class Blueprints(QObject):
    changed = Signal()
    _reported = Signal(str)

    def __init__(self, controller: Controller, manage: Manage, profile_editor: ProfileEditor) -> None:
        super().__init__(controller)
        self._controller = controller
        self._manage = manage
        self._editor = profile_editor
        self._names: list[str] = []
        self._name = ""
        self._items: list[dict[str, Any]] = []
        # The background thread emits this signal, so the slot must be queued to the Qt thread.
        self._reported.connect(controller.show, Qt.ConnectionType.QueuedConnection)
        profile_editor.saved.connect(self.load)

    names = Property(list, lambda self: self._names, notify=changed)
    name = Property(str, lambda self: self._name, notify=changed)
    items = Property(list, lambda self: self._items, notify=changed)

    @Slot()
    def load(self) -> None:
        """Read the folders again. This needs no device."""
        try:
            self._names = blueprints.names()
            if self._name not in self._names:
                self._name = self._names[0] if self._names else ""
            found = blueprints.items(self._name) if self._name else []
            self._items = [
                {"name": item.path.name, "kind": KIND_NAMES[item.kind], "technical": describe_file(item.path)}
                for item in found
            ]
        except REPORTED as error:
            self._controller.show_error(describe(error))
        self.changed.emit()

    def _do(self, action: Callable[[], object]) -> None:
        """Run a short action on the files of the blueprints, then show the result."""
        try:
            action()
        except REPORTED as error:
            self._controller.show_error(describe(error))
        else:
            self._controller.show("")
        self.load()

    @Slot(str)
    def select(self, name: str) -> None:
        self._name = name
        self.load()

    @Slot(str)
    def create(self, name: str) -> None:
        def action() -> None:
            blueprints.create(name)
            self._name = name

        self._do(action)

    @Slot(str)
    def remove(self, name: str) -> None:
        """Delete a whole blueprint."""
        self._do(lambda: blueprints.delete(name))

    @Slot(str, str)
    def removeItem(self, name: str, item: str) -> None:
        self._do(lambda: blueprints.remove(name, item))

    @Slot(str)
    def newProfile(self, title: str) -> None:
        self._do(
            lambda: self._editor.open(editor.Profile.create(title), blueprints.new_profile_path(self._name, title))
        )

    @Slot(str)
    def editProfile(self, item: str) -> None:
        def action() -> None:
            path = blueprints.find(self._name, item).path
            content = path.read_bytes()
            profile = editor.Profile.load(content, signed=True)
            self._editor.open(profile, path, SIGNED if envelope.is_signed(content) else "")

        self._do(action)

    def _export(self, item: str, suffix: str, convert: Callable[[bytes], bytes]) -> Path:
        path = blueprints.find(self._name, item).path
        copy = new_export(path.stem + suffix)
        copy = copy.with_name(copy.name + path.suffix)
        exports.write_new_private_file(copy, convert(path.read_bytes()))
        return copy

    @Slot(str)
    def exportProfile(self, item: str) -> None:
        try:
            copy = self._export(item, "", lambda content: content)
        except REPORTED as error:
            self._controller.show_error(describe(error))
        else:
            self._controller.show(f"Saved {copy}. The file can contain passwords.")

    @Slot(str, QUrl, QUrl, str, result=str)
    def signProfile(self, item: str, certificate: QUrl, key: QUrl, password: str) -> str:
        """Save a signed copy. Without a certificate the selected identity signs. Returns the reason for a failure."""
        try:
            if certificate.isEmpty():
                signer = signing.from_identity(identity.load(str(self._manage.property("identity"))))
            else:
                key_file = None if key.isEmpty() else Path(key.toLocalFile())
                signer = signing.read(Path(certificate.toLocalFile()), key_file, password)
            copy = self._export(item, " signed", lambda content: signing.sign(content, signer))
        except REPORTED as error:
            return describe(error)
        self._controller.show(f"Saved {copy}, signed by {signer.name}. {signer.warning}".strip())
        return ""

    def _finish(self, message: str) -> None:
        self._controller.show(message)
        self.load()

    @Slot(list)
    def addFiles(self, files: list[QUrl]) -> None:
        work = asyncio.to_thread(add_files, self._name, [Path(file.toLocalFile()) for file in files])
        self._controller.start("Copying the files.", work, lambda _: self._finish(""))

    @Slot()
    def addHomeScreen(self) -> None:
        if target := self._controller.target:
            work = add_home_screen(target, self._name)
            self._controller.start("Reading the home screen.", work, lambda _: self._finish(""))

    @Slot(str, list)
    def apply(self, name: str, udids: list[str]) -> None:
        if self._controller.target is None:
            return
        supervisor = str(self._manage.property("identity"))
        has_profile = any(item["kind"] == KIND_NAMES["profile"] for item in self._items)

        def show(count: int) -> None:
            devices = "the device" if count == 1 else f"{count} devices"
            approve = " Now approve the profile in the Settings app." if has_profile and not supervisor else ""
            self._controller.show(f"The blueprint is applied to {devices}.{approve}")

        targets = [self._controller.address(udid) for udid in udids]
        work = apply(targets, name, supervisor, self._reported.emit)
        self._controller.start("Applying the blueprint. Keep the device connected.", work, show)

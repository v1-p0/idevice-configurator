# ABOUTME: The state and actions of the page that manages a device: profiles, identities, supervision and erase.
# ABOUTME: With a selected identity a supervised device accepts profiles without a prompt.
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pymobiledevice3.lockdown import LockdownClient
from PySide6.QtCore import Property, QUrl, Signal, Slot

from idevice_configurator import device, identity, passcode, profiles, provisioning, supervision
from idevice_configurator.device import Target
from idevice_configurator.errors import REPORTED, describe
from idevice_configurator.gui.controller import Controller
from idevice_configurator.gui.features import Feature

RESTRICTIONS = sorted(
    ({"key": key, "label": profiles.restriction_label(key)} for key in profiles.DENY_KEYS | profiles.FORCE_KEYS),
    key=lambda item: item["label"].casefold(),
)


async def _profiles(lockdown: LockdownClient) -> list[dict[str, Any]]:
    return [asdict(profile) for profile in await supervision.list_profiles(lockdown)]


async def list_profiles(target: Target) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        return await _profiles(lockdown)


async def install_profile(target: Target, content: bytes, name: str | None) -> list[dict[str, Any]]:
    supervisor = identity.load(name) if name else None
    async with device.connect(target.udid, host=target.host) as lockdown:
        await supervision.install_profile(lockdown, content, supervisor)
        return await _profiles(lockdown)


async def remove_profile(target: Target, identifier: str, name: str | None) -> list[dict[str, Any]]:
    supervisor = identity.load(name) if name else None
    async with device.connect(target.udid, host=target.host) as lockdown:
        await supervision.remove_profile(lockdown, identifier, supervisor)
        return await _profiles(lockdown)


async def _provisioning(lockdown: LockdownClient) -> list[dict[str, Any]]:
    return [asdict(profile) for profile in await provisioning.list_all(lockdown)]


async def list_provisioning(target: Target) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        return await _provisioning(lockdown)


async def install_provisioning(target: Target, file: Path) -> list[dict[str, Any]]:
    content = file.read_bytes()
    async with device.connect(target.udid, host=target.host) as lockdown:
        await provisioning.install(lockdown, content)
        return await _provisioning(lockdown)


async def remove_provisioning(target: Target, uuid: str) -> list[dict[str, Any]]:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await provisioning.remove(lockdown, uuid)
        return await _provisioning(lockdown)


async def set_wallpaper(target: Target, file: Path, name: str) -> None:
    supervisor = identity.load(name)
    image = file.read_bytes()
    async with device.connect(target.udid, host=target.host) as lockdown:
        await supervision.set_wallpaper(lockdown, image, "both", supervisor)


async def save_token(target: Target, name: str) -> Path:
    supervisor = identity.load(name)
    async with device.connect(target.udid, host=target.host) as lockdown:
        return await passcode.save_token(lockdown, supervisor)


async def clear_passcode(target: Target, name: str) -> None:
    supervisor = identity.load(name)
    async with device.connect(target.udid, host=target.host) as lockdown:
        await passcode.clear(lockdown, supervisor)


async def supervise(target: Target, name: str) -> None:
    supervisor = identity.load(name)
    async with device.connect(target.udid, host=target.host) as lockdown:
        await supervision.supervise(lockdown, supervisor, activate=True)


async def erase(target: Target) -> None:
    async with device.connect(target.udid, host=target.host) as lockdown:
        await supervision.erase(lockdown)


class Manage(Feature):
    changed = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._profiles: list[dict[str, Any]] = []
        self._loaded = False
        self._provisioning: list[dict[str, Any]] = []
        self._identities: list[str] = []
        self._identity = ""
        self._identity_facts = ""
        self._read_identities()

    profiles = Property(list, lambda self: self._profiles, notify=changed)
    provisioning = Property(list, lambda self: self._provisioning, notify=changed)
    identities = Property(list, lambda self: self._identities, notify=changed)
    identity = Property(str, lambda self: self._identity, notify=changed)
    identityFacts = Property(str, lambda self: self._identity_facts, notify=changed)
    restrictions = Property(list, lambda self: RESTRICTIONS, constant=True)
    loaded = Property(bool, lambda self: self._loaded, notify=changed)

    def _clear(self) -> None:
        self._profiles = []
        self._loaded = False
        self._provisioning = []
        self.changed.emit()

    def _read_identities(self) -> None:
        try:
            self._identities = [item.name for item in identity.list_all()]
        except (*REPORTED, ValueError) as error:
            self._controller.show_error(f"Cannot read the identities: {describe(error)}")

    def _show_profiles(self, found: list[dict[str, Any]], message: str = "") -> None:
        self._profiles = found
        self._loaded = True
        self._controller.show(message)
        self.changed.emit()

    @Slot()
    def load(self) -> None:
        if target := self._target:
            self._controller.start("Reading the profiles.", list_profiles(target), self._show_profiles)

    def _install(self, make: Callable[[], bytes]) -> None:
        try:
            content = make()
        except REPORTED as error:
            self._controller.show_error(describe(error))
            return
        name = self._identity or None
        message = "Installed." if name else "Now approve the profile in the Settings app of the device."
        if target := self._target:
            work = install_profile(target, content, name)
            self._controller.start("Sending the profile.", work, lambda found: self._show_profiles(found, message))

    @Slot(QUrl)
    def installFile(self, file: QUrl) -> None:
        self._install(Path(file.toLocalFile()).read_bytes)

    @Slot(str, str, bool)
    def installWifi(self, ssid: str, password: str, hidden: bool) -> None:
        self._install(lambda: profiles.wifi(ssid, password, hidden=hidden))

    @Slot(str)
    def installKiosk(self, bundle_identifier: str) -> None:
        self._install(lambda: profiles.kiosk(bundle_identifier))

    @Slot(list)
    def installRestrictions(self, keys: list[str]) -> None:
        deny = [key for key in keys if key in profiles.DENY_KEYS]
        force = [key for key in keys if key in profiles.FORCE_KEYS]
        self._install(lambda: profiles.restrictions(deny, force))

    @Slot(str)
    def removeProfile(self, identifier: str) -> None:
        if target := self._target:
            work = remove_profile(target, identifier, self._identity or None)
            self._controller.start("Removing the profile.", work, self._show_profiles)

    @Slot(str)
    def selectIdentity(self, name: str) -> None:
        self._identity = name
        try:
            self._identity_facts = identity.describe(name) if name else ""
        except REPORTED:  # an action with this identity shows the error
            self._identity_facts = ""
        self.changed.emit()

    @Slot(str, str)
    def createIdentity(self, name: str, organization: str) -> None:
        try:
            created = identity.create(name, organization)
        except REPORTED as error:
            self._controller.show_error(describe(error))
            return
        self._read_identities()
        self._controller.show(f"Keep a copy of {created.path}. Without it you cannot manage the devices it supervises.")
        self.selectIdentity(created.name)

    def _show_provisioning(self, found: list[dict[str, Any]]) -> None:
        self._provisioning = found
        self._controller.show("")
        self.changed.emit()

    @Slot()
    def loadProvisioning(self) -> None:
        if target := self._target:
            self._controller.start("Reading the profiles.", list_provisioning(target), self._show_provisioning)

    @Slot(QUrl)
    def installProvisioning(self, file: QUrl) -> None:
        if target := self._target:
            work = install_provisioning(target, Path(file.toLocalFile()))
            self._controller.start("Sending the profile.", work, self._show_provisioning)

    @Slot(str)
    def removeProvisioning(self, uuid: str) -> None:
        if target := self._target:
            work = remove_provisioning(target, uuid)
            self._controller.start("Removing the profile.", work, self._show_provisioning)

    @Slot(QUrl)
    def setWallpaper(self, file: QUrl) -> None:
        if (target := self._target) and self._identity:
            work = set_wallpaper(target, Path(file.toLocalFile()), self._identity)
            self._controller.start(
                "Setting the wallpaper.", work, lambda _: self._controller.show("The wallpaper is set.")
            )

    @Slot(str)
    def saveToken(self, udid: str) -> None:
        if (target := self._controller.confirmed_target(udid)) and self._identity:
            work = save_token(target, self._identity)
            self._controller.start(
                "Getting the token.", work, lambda path: self._controller.show(f"Saved the unlock token: {path}")
            )

    @Slot(str)
    def clearPasscode(self, udid: str) -> None:
        if (target := self._controller.confirmed_target(udid)) and self._identity:
            work = clear_passcode(target, self._identity)
            self._controller.start(
                "Removing the passcode.", work, lambda _: self._controller.show("The passcode is removed.")
            )

    @Slot(str)
    def supervise(self, udid: str) -> None:
        if (target := self._controller.confirmed_target(udid)) and self._identity:
            work = supervise(target, self._identity)
            self._controller.start("Supervising the device.", work, lambda _: self._controller.select(target.udid))

    @Slot(str)
    def erase(self, udid: str) -> None:
        if target := self._controller.confirmed_target(udid):
            message = "The device is erasing itself."
            self._controller.start("Erasing the device.", erase(target), lambda _: self._controller.show(message))

# ABOUTME: Finds the device to work on and opens a paired lockdown connection to it, by USB or over the network.
# ABOUTME: With several devices attached the user must name one, so no command can hit the wrong phone.
import sys
import time
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager, suppress
from typing import NamedTuple

from pymobiledevice3.exceptions import (
    ConnectionFailedToUsbmuxdError,
    DeviceNotFoundError,
    NoDeviceConnectedError,
    NotPairedError,
    PyMobileDevice3Exception,
)
from pymobiledevice3.lockdown import LockdownClient, create_using_mobdev2, create_using_usbmux
from pymobiledevice3.usbmux import list_devices

from idevice_configurator import traffic
from idevice_configurator.errors import LOST, SupervisorError, UnreachableError
from idevice_configurator.identity import Identity

PAIR_TIMEOUT_SECONDS = 60
ASLEEP = "A locked iPhone can be asleep. Unlock it and try again."


class Target(NamedTuple):
    """A device, and its address if it is on the network and not attached."""

    udid: str
    host: str | None = None


async def attached_udids() -> list[str]:
    # A device reachable over both USB and Wi-Fi is listed twice.
    return list(dict.fromkeys(device.serial for device in await list_devices()))


def _only(attached: list[str]) -> str:
    if not attached:
        raise SupervisorError("No device is attached. Connect it by USB and unlock it.")
    if len(attached) > 1:
        raise SupervisorError(f"Several devices are attached. Choose one with --udid: {', '.join(attached)}")
    return attached[0]


async def _connect_network(udid: str, host: str | None) -> LockdownClient:
    """Use the stored pairing of the device. Without an address, search the network with Bonjour."""
    if host is None:
        with suppress(DeviceNotFoundError):  # a search can miss a device that is there, so search twice
            return await create_using_mobdev2(None, udid)
    try:
        return await create_using_mobdev2(host, udid)
    except NoDeviceConnectedError as error:
        raise UnreachableError(f"No device answers at {host}. {ASLEEP}") from error
    except (DeviceNotFoundError, NotPairedError) as error:
        if host is None:
            raise UnreachableError(
                f"Device {udid} is not attached, and was not found on the network. {ASLEEP}"
            ) from error
        raise SupervisorError(
            f"The device at {host} did not accept the pairing of {udid}. Pair that device by USB first."
        ) from error


async def _open(udid: str | None, host: str | None) -> LockdownClient:
    if host is not None:
        if udid is None:
            raise SupervisorError("--host needs --udid, because the pairing belongs to one device.")
        return await _connect_network(udid, host)
    try:
        attached = await attached_udids()
    except ConnectionFailedToUsbmuxdError:
        if udid is None:
            raise
        attached = []  # usbmuxd ends when the last cable is removed, and the network does not need it
    if udid is None:
        serial = _only(attached)
    else:
        serial = next((item for item in attached if item.replace("-", "") == udid.replace("-", "")), None)
        if serial is None:
            return await _connect_network(udid, None)
    return await create_using_usbmux(serial=serial, autopair=False)


# The open connections to devices on the network that other work can use. All of it runs in one event loop.
_shared: dict[str, LockdownClient] = {}


@contextmanager
def shared(udid: str, lockdown: LockdownClient) -> Generator[None]:
    """Let `connect` give out this connection. The caller keeps it open, and closes it."""
    _shared[udid] = lockdown
    try:
        yield
    finally:
        _shared.pop(udid, None)


async def _shared_connection(udid: str) -> LockdownClient | None:
    if lockdown := _shared.get(udid):
        with suppress(*LOST):
            await lockdown.get_value()  # shows that the device answers, and reads its name and other values again
            return lockdown
    return None


def is_shared(udid: str) -> bool:
    return udid in _shared


async def response_time(target: Target) -> float | None:
    """The seconds until the device answers a small question.

    Over the network it asks only on the shared connection. When a second one closes, iOS can end running work.
    """
    if target.host is None:
        async with connect(target.udid, pair=False) as lockdown:
            return await ask(lockdown)
    lockdown = _shared.get(target.udid)
    return await ask(lockdown) if lockdown else None


async def ask(lockdown: LockdownClient) -> float:
    """The seconds until the device answers a small question."""
    start = time.perf_counter()
    await lockdown.get_value(key="ProductVersion")
    return time.perf_counter() - start


@asynccontextmanager
async def connect(
    udid: str | None = None, *, pair: bool = True, host: str | None = None
) -> AsyncGenerator[LockdownClient]:
    """Prefer USB. A named device that is not attached is searched on the network."""
    if udid is not None and host is not None and (existing := await _shared_connection(udid)):
        yield existing
        return
    async with await _open(udid, host) as lockdown:
        traffic.total.count(lockdown)
        if pair and not lockdown.paired:
            print("Unlock the device and tap Trust.", file=sys.stderr)
            await lockdown.pair(timeout=PAIR_TIMEOUT_SECONDS)
            if not await lockdown.validate_pairing():
                raise SupervisorError("The device did not accept the pairing.")
        yield lockdown


async def pair_supervised(lockdown: LockdownClient, identity: Identity) -> None:
    try:
        await lockdown.pair_supervised(identity.path, timeout=PAIR_TIMEOUT_SECONDS)
    except PyMobileDevice3Exception as error:
        raise SupervisorError(f"The device did not accept identity {identity.name!r}: {error!r}") from error

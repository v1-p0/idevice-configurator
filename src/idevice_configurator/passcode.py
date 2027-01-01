# ABOUTME: Removes a forgotten passcode from a supervised device with an unlock token that was saved earlier.
# ABOUTME: A token is a secret. Each one is a file, readable only by its owner, in the user's data directory.
import re
from pathlib import Path

from pymobiledevice3.exceptions import PasscodeSetError
from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.mobile_config import MobileConfigService

from idevice_configurator import identity, private_files, supervision
from idevice_configurator.errors import SupervisorError
from idevice_configurator.identity import Identity


def _path(udid: str | None) -> Path:
    # The device sends its UDID, so it must not be able to name another file.
    if udid is None or not re.fullmatch(r"[0-9A-Za-z-]+", udid):
        raise SupervisorError("The device has an invalid UDID.")
    return identity.directory().with_name("unlock-tokens") / f"{udid}.token"


async def save_token(lockdown: LockdownClient, supervisor: Identity) -> Path:
    """Get a token while the device has no passcode. It replaces an earlier token of the device."""
    path = _path(lockdown.udid)
    async with MobileConfigService(lockdown) as service:
        await supervision.escalate(service, supervisor)
        try:
            token = await service.request_unlock_token()
        except PasscodeSetError as error:
            raise SupervisorError(
                "iOS gives an unlock token only to a device without a passcode. "
                "Remove the passcode in the Settings app, save the token, and then set the passcode again."
            ) from error
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    private_files.replace(path, token)
    return path


async def clear(lockdown: LockdownClient, supervisor: Identity) -> None:
    try:
        token = _path(lockdown.udid).read_bytes()
    except FileNotFoundError as error:
        raise SupervisorError(
            "There is no unlock token for this device, and iOS gives none while a passcode is set."
        ) from error
    async with MobileConfigService(lockdown) as service:
        await supervision.escalate(service, supervisor)
        await service.clear_passcode(token)

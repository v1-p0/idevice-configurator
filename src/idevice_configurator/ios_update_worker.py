# ABOUTME: The process that installs iOS on one device, or brings a device back from recovery mode.
# ABOUTME: It is separate because the library waits for a device without a limit. It writes its progress as JSON lines.
import asyncio
import json
import logging
import sys
from contextlib import suppress
from typing import Any

from ipsw_parser.ipsw import IPSW
from pymobiledevice3.irecv import IRecv
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.restore.base_restore import Behavior
from pymobiledevice3.restore.consts import PROGRESS_BAR_OPERATIONS
from pymobiledevice3.restore.device import Device
from pymobiledevice3.restore.restore import Restore

from idevice_configurator.errors import SupervisorError, describe
from idevice_configurator.ios_update import LEAVE_HINT


def report(**message: Any) -> None:
    # The app can end before the installation. That must not stop the installation.
    with suppress(OSError):
        print(json.dumps(message), flush=True)


class ReportedRestore(Restore):
    async def restore_device(self) -> None:
        report(stage="Waiting for the device to start the installation.")
        await super().restore_device()

    async def _connect_to_restored_service(self) -> None:
        await super()._connect_to_restored_service()
        report(installing=True, stage="Installing iOS. Do not disconnect the device.")

    async def handle_progress_msg(self, message: dict[str, Any]) -> None:
        operation = PROGRESS_BAR_OPERATIONS.get(message["Operation"], "")
        percent = message.get("Progress")
        if operation:
            name = operation.replace("_", " ").lower()
            report(stage=f"Installing iOS ({name}). Do not disconnect the device.")
        if isinstance(percent, int) and 0 <= percent <= 100:
            report(percent=percent)
        await super().handle_progress_msg(message)


async def install(udid: str, path: str) -> None:
    async with await create_using_usbmux(serial=udid, connection_type="USB", autopair=False) as lockdown:
        restore = ReportedRestore(IPSW.create_from_path(path), Device(lockdown=lockdown), behavior=Behavior.Update)
        if restore.build_identity.restore_behavior != Behavior.Update.value:
            raise SupervisorError("The file can only erase the device.")
        report(stage="Starting the recovery mode. Do not disconnect the device.")
        await restore.update()


def leave() -> None:
    with IRecv(timeout=5) as recovery:
        recovery.set_autoboot(True)
        recovery.reboot()


def main(arguments: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    try:
        if arguments[0] == "leave":
            leave()
        else:
            asyncio.run(install(*arguments[1:]))
    except Exception as error:  # the only way to tell the app about any problem
        logging.exception("The work failed.")
        report(
            error=describe(error) if arguments[0] == "leave" else f"The update failed: {describe(error)} {LEAVE_HINT}"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

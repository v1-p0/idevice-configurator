# ABOUTME: Lists, installs and removes the provisioning profiles that let a device run signed apps.
# ABOUTME: These are not configuration profiles: developers and companies sign their own apps with them.
import io
from dataclasses import dataclass

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.misagent import MisagentService

from idevice_configurator.errors import SupervisorError


@dataclass(frozen=True)
class Provisioning:
    uuid: str
    name: str
    expires: str


async def list_all(lockdown: LockdownClient) -> list[Provisioning]:
    async with MisagentService(lockdown) as service:
        found = [profile.plist for profile in await service.copy_all()]
    return [
        Provisioning(str(item.get("UUID", "")), str(item.get("Name", "")), str(item.get("ExpirationDate", "")))
        for item in found
    ]


async def install(lockdown: LockdownClient, content: bytes) -> None:
    if b"<?xml" not in content:
        raise SupervisorError("The file is not a provisioning profile.")
    async with MisagentService(lockdown) as service:
        await service.install(io.BytesIO(content))


async def remove(lockdown: LockdownClient, uuid: str) -> None:
    if uuid not in [profile.uuid for profile in await list_all(lockdown)]:
        raise SupervisorError(f"Provisioning profile {uuid} is not installed.")
    async with MisagentService(lockdown) as service:
        await service.remove(uuid)

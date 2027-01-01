# ABOUTME: Supervision, configuration profiles and the wallpaper on a connected device.
# ABOUTME: Turns the MCInstall service's refusals into messages that say what to do next.
from dataclasses import dataclass
from typing import Any

from pymobiledevice3.exceptions import CloudConfigurationAlreadyPresentError, ProfileError
from pymobiledevice3.lockdown_service_provider import LockdownServiceProvider
from pymobiledevice3.services.mobile_activation import MobileActivationService
from pymobiledevice3.services.mobile_config import MobileConfigService, WallpaperScreen

from idevice_configurator.errors import SupervisorError
from idevice_configurator.identity import Identity


@dataclass(frozen=True)
class Status:
    supervised: bool
    organization: str | None
    mdm_enrolled: bool


@dataclass(frozen=True)
class InstalledProfile:
    identifier: str
    name: str
    uuid: str
    organization: str


async def status(lockdown: LockdownServiceProvider) -> Status:
    async with MobileConfigService(lockdown) as service:
        configuration = await service.get_cloud_configuration() or {}
    return Status(
        supervised=bool(configuration.get("IsSupervised")),
        organization=configuration.get("OrganizationName"),
        mdm_enrolled="ConfigurationURL" in configuration,
    )


async def supervise(lockdown: LockdownServiceProvider, identity: Identity, *, activate: bool = False) -> None:
    """Supervise an erased device. Activation contacts Apple's servers, so it needs the caller's consent."""
    activation = MobileActivationService(lockdown)
    if await activation.state() == "Unactivated":
        if not activate:
            raise SupervisorError(
                "The device is not activated. Add --activate to activate it, which sends its identifiers to Apple."
            )
        await activation.activate()
    async with MobileConfigService(lockdown) as service:
        try:
            await service.supervise(identity.organization, identity.path)
        except CloudConfigurationAlreadyPresentError as error:
            raise SupervisorError(
                "The device is already set up. iOS accepts supervision only on an erased device: "
                "make a backup, then use 'erase', and run this again while it shows the Hello screen."
            ) from error


async def erase(lockdown: LockdownServiceProvider) -> None:
    async with MobileConfigService(lockdown) as service:
        await service.erase_device(preserve_data_plan=True, disallow_proximity_setup=False)


async def list_profiles(lockdown: LockdownServiceProvider) -> list[InstalledProfile]:
    async with MobileConfigService(lockdown) as service:
        metadata: dict[str, dict[str, Any]] = (await service.get_profile_list()).get("ProfileMetadata", {})
    names = ("PayloadDisplayName", "PayloadUUID", "PayloadOrganization")
    return [
        InstalledProfile(identifier, *(str(profile.get(name, "")) for name in names))
        for identifier, profile in metadata.items()
    ]


async def escalate(service: MobileConfigService, identity: Identity) -> None:
    try:
        await service.escalate(identity.path)
    except ProfileError as error:
        raise SupervisorError(f"The device is not supervised by identity {identity.name!r}.") from error


async def check_supervisor(lockdown: LockdownServiceProvider, identity: Identity) -> None:
    """Stop with an error if the device is not supervised by the identity."""
    async with MobileConfigService(lockdown) as service:
        await escalate(service, identity)


async def install_profile(lockdown: LockdownServiceProvider, profile: bytes, identity: Identity | None) -> None:
    """Install silently with the supervision identity, or without one through a prompt on the device."""
    if identity is not None:
        # A separate connection, because the silent install below does its own escalation.
        await check_supervisor(lockdown, identity)
    async with MobileConfigService(lockdown) as service:
        if identity is None:
            await service.install_profile(profile)
        else:
            await service.install_profile_silent(identity.path, profile)


async def remove_profile(lockdown: LockdownServiceProvider, identifier: str, identity: Identity | None) -> None:
    if identifier not in [profile.identifier for profile in await list_profiles(lockdown)]:
        raise SupervisorError(f"Profile {identifier} is not installed.")
    async with MobileConfigService(lockdown) as service:
        if identity is not None:
            await escalate(service, identity)
        await service.remove_profile(identifier)


def require_picture(image: bytes) -> None:
    if not image.startswith((b"\x89PNG", b"\xff\xd8\xff")):
        raise SupervisorError("The wallpaper must be a PNG or JPEG file.")


async def set_wallpaper(lockdown: LockdownServiceProvider, image: bytes, screen: str, identity: Identity) -> None:
    """Set the picture of the "lock" screen, the "home" screen or "both". iOS allows this only to the supervisor."""
    require_picture(image)
    async with MobileConfigService(lockdown) as service:
        await escalate(service, identity)
        await service.set_wallpaper(image, WallpaperScreen[screen.upper()])

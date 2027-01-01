# ABOUTME: Takes pictures of the screen of a device, and prepares the device for that.
# ABOUTME: Apple offers this only to developers: it needs Developer Mode, and a disk image from Apple on the device.
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from pymobiledevice3.exceptions import AlreadyMountedError, DeveloperModeIsNotEnabledError
from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.lockdown_service_provider import LockdownServiceProvider
from pymobiledevice3.remote.userspace_tunnel import UserspaceRsdTunnel
from pymobiledevice3.services.amfi import AmfiService
from pymobiledevice3.services.dvt.instruments.dvt_provider import DvtProvider
from pymobiledevice3.services.dvt.instruments.screenshot import Screenshot
from pymobiledevice3.services.mobile_image_mounter import (
    MobileImageMounterService,
    auto_mount,
    image_type_for_device,
    uses_personalized_image,
)
from pymobiledevice3.services.screenshot import ScreenshotService

from idevice_configurator.errors import SupervisorError

NOT_PREPARED = (
    "The device is not prepared to show its screen. Prepare it first ('screen prepare'), also after each restart."
)
DEVELOPER_MODE_OFF = (
    "Developer Mode is off. On the device, open Settings, Privacy & Security, Developer Mode, and switch it on. "
    "The device restarts. Then prepare it again."
)


@asynccontextmanager
async def _developer_services(lockdown: LockdownClient) -> AsyncGenerator[LockdownServiceProvider]:
    """iOS 17 moved the developer services into a tunnel. This one runs in the process and needs no root."""
    if not uses_personalized_image(lockdown):
        yield lockdown
        return
    async with UserspaceRsdTunnel(serial=lockdown.udid) as tunnel:
        yield tunnel


async def prepare(lockdown: LockdownClient) -> None:
    """Put Apple's disk image for developers on the device. A missing image is downloaded from GitHub."""
    if lockdown.has_developer_mode and not await lockdown.get_developer_mode_status():
        await AmfiService(lockdown).reveal_developer_mode_option_in_ui()
        raise SupervisorError(DEVELOPER_MODE_OFF)
    async with _developer_services(lockdown) as services:
        try:
            await auto_mount(services)
        except AlreadyMountedError:
            pass
        except DeveloperModeIsNotEnabledError as error:
            raise SupervisorError(DEVELOPER_MODE_OFF) from error


@asynccontextmanager
async def camera(lockdown: LockdownClient) -> AsyncGenerator[Callable[[], Awaitable[bytes]]]:
    """A function that returns the current screen as an image, usually PNG."""
    async with MobileImageMounterService(lockdown) as mounter:
        if not await mounter.is_image_mounted(image_type_for_device(lockdown)):
            raise SupervisorError(NOT_PREPARED)
    async with _developer_services(lockdown) as services:
        if services is lockdown:
            async with ScreenshotService(lockdown) as service:
                yield service.take_screenshot
        else:
            async with DvtProvider(services) as provider, Screenshot(provider) as screenshot:
                yield screenshot.get_screenshot

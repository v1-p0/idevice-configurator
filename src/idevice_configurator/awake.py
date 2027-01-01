# ABOUTME: Keeps an iPhone awake while the app uses it over Wi-Fi, because a locked iPhone leaves the network.
# ABOUTME: It holds one connection that all other work on this device shares.
import asyncio

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.power_assertion import PowerAssertionService

from idevice_configurator import device
from idevice_configurator.device import Target

# The request that iTunes uses for its synchronization over Wi-Fi.
ASSERTION = "AMDPowerAssertionTypeWirelessSync"
# iOS drops the services when the user locks the device, so ask often. If this program ends, the request ends soon.
RENEW_SECONDS = 60
ASSERTION_SECONDS = 180


async def hold(lockdown: LockdownClient) -> None:
    """Keep the device awake until the caller cancels this, or raise if the device refuses or is gone."""
    while True:
        async with (
            PowerAssertionService(lockdown) as service,
            service.create_power_assertion(ASSERTION, "idevice-configurator", ASSERTION_SECONDS),
        ):
            await asyncio.sleep(RENEW_SECONDS)


async def keep_awake(target: Target) -> None:
    """Run until the caller cancels this, or raise if the device leaves the network."""
    async with device.connect(target.udid, host=target.host) as lockdown:
        with device.shared(target.udid, lockdown):
            await hold(lockdown)

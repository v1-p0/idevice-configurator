# ABOUTME: Integration tests: the supervision module against the simulated device's MCInstall and lockdown services.
# ABOUTME: They cover the order supervise, install silently, re-pair, and the refusal on a device already set up.
import plistlib

import pytest
from simulator import SimulatedIPhone, SimulatedUsbmuxd

from idevice_configurator import device, identity, profiles, supervision
from idevice_configurator.errors import SupervisorError


async def test_supervise_registers_the_identity(iphone: SimulatedIPhone) -> None:
    work = identity.create("work", "Example Org")
    async with device.connect() as lockdown:
        assert not (await supervision.status(lockdown)).supervised
        await supervision.supervise(lockdown, work)
        status = await supervision.status(lockdown)
    assert status.supervised
    assert status.organization == "Example Org"
    assert len(iphone.supervisor_certificates) == 1


async def test_supervise_refuses_a_device_that_was_already_set_up(iphone: SimulatedIPhone) -> None:
    iphone.setup_done = True
    async with device.connect() as lockdown:
        with pytest.raises(SupervisorError, match="erase"):
            await supervision.supervise(lockdown, identity.create("work", "Example Org"))
    assert iphone.cloud_configuration is None


async def test_silent_install_needs_the_matching_identity(iphone: SimulatedIPhone) -> None:
    work, other = identity.create("work", "Example Org"), identity.create("other", "Other Org")
    kiosk = profiles.kiosk("com.example.notes")
    async with device.connect() as lockdown:
        await supervision.supervise(lockdown, work)
        with pytest.raises(SupervisorError, match="not supervised by identity 'other'"):
            await supervision.install_profile(lockdown, kiosk, other)
        assert iphone.profiles == {}
        await supervision.install_profile(lockdown, kiosk, work)
    assert list(iphone.profiles) == [plistlib.loads(kiosk)["PayloadIdentifier"]]
    assert iphone.prompted_installs == 0


async def test_supervised_pairing_needs_no_trust_prompt(iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd) -> None:
    work = identity.create("work", "Example Org")
    async with device.connect() as lockdown:
        await supervision.supervise(lockdown, work)
    iphone.trusted = False
    async with device.connect(pair=False) as lockdown:
        await device.pair_supervised(lockdown, work)
    assert iphone.trusted
    assert iphone.udid in usbmuxd.pair_records


async def test_several_devices_need_an_explicit_choice(
    iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path_factory: pytest.TempPathFactory
) -> None:
    second = SimulatedIPhone(tmp_path_factory.mktemp("second"), udid="00008110-0000000000000002")
    usbmuxd.devices.append(second)
    with pytest.raises(SupervisorError, match="--udid"):
        async with device.connect():
            pass
    async with device.connect(second.udid) as lockdown:
        assert lockdown.udid == second.udid

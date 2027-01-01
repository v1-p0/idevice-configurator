# ABOUTME: End-to-end tests of one command that runs on all attached devices.
# ABOUTME: A problem with one device must not stop the others, and must still give a failure status.
from pathlib import Path

from commands import run
from simulator import SimulatedIPhone, SimulatedUsbmuxd

SECOND = "00008110-0000000000000002"


def test_a_command_runs_on_each_device(iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path: Path) -> None:
    second = SimulatedIPhone(tmp_path, SECOND)
    usbmuxd.devices.append(second)
    result = run("--all-devices", "restart")
    assert iphone.power_requests == second.power_requests == ["Restart"]
    assert iphone.udid in result.stderr
    assert SECOND in result.stderr


def test_a_problem_with_one_device_does_not_stop_the_others(
    iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path: Path
) -> None:
    second = SimulatedIPhone(tmp_path, SECOND)
    usbmuxd.devices.append(second)
    del iphone.services["com.apple.mobile.diagnostics_relay"]
    result = run("--all-devices", "restart", code=1)
    assert second.power_requests == ["Restart"]
    assert f"1 of 2 devices failed: {iphone.udid}" in result.stderr


def test_it_is_refused_where_it_is_dangerous_or_has_no_meaning(iphone: SimulatedIPhone) -> None:
    assert "--all-devices" in run("--all-devices", "erase", "--confirm", iphone.udid, code=1).stderr
    assert not iphone.erased
    assert "--udid" in run("--all-devices", "--udid", iphone.udid, "restart", code=1).stderr
    assert iphone.power_requests == []


def test_no_device_is_an_error(usbmuxd: SimulatedUsbmuxd) -> None:
    del usbmuxd
    assert "No device" in run("--all-devices", "restart", code=1).stderr

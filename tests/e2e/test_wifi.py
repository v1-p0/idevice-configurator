# ABOUTME: End-to-end tests of the connection over Wi-Fi: the switch on the device, and commands without a cable.
# ABOUTME: The simulated device listens on a loopback address. The search with Bonjour is not covered here.
import json
from pathlib import Path

from commands import run
from simulator import SimulatedIPhone


def test_wifi_connections_are_switched_on_and_off(iphone: SimulatedIPhone) -> None:
    assert json.loads(run("--json", "wifi", "status").stdout) == {"wifi_connections": False}
    run("wifi", "on")
    assert iphone.wifi_connections is True
    assert json.loads(run("--json", "wifi", "status").stdout) == {"wifi_connections": True}
    run("wifi", "off")
    assert iphone.wifi_connections is False


def test_a_command_uses_the_network_address(wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path) -> None:
    device, address = wifi_iphone
    (device.media / "DCIM").mkdir()
    (device.media / "DCIM/photo.jpg").write_bytes(b"jpeg")
    run("--udid", device.udid, "--host", address, "photos", "pull", tmp_path / "out")
    assert [path.read_bytes() for path in (tmp_path / "out").rglob("photo.jpg")] == [b"jpeg"]
    assert device.heartbeats == 1


def test_a_backup_runs_over_the_network(wifi_iphone: tuple[SimulatedIPhone, str], tmp_path: Path) -> None:
    device, address = wifi_iphone
    device.backup_source.mkdir()
    (device.backup_source / "Manifest.plist").write_bytes(b"manifest")
    run("--udid", device.udid, "--host", address, "backup", "create", tmp_path / "backups")
    assert (tmp_path / "backups" / device.udid / "Manifest.plist").read_bytes() == b"manifest"


def test_the_address_needs_the_device_and_its_pairing(wifi_iphone: tuple[SimulatedIPhone, str]) -> None:
    device, address = wifi_iphone
    assert "--udid" in run("--host", address, "info", code=1).stderr
    assert "No device" in run("--udid", device.udid, "--host", "127.0.0.9", "info", code=1).stderr
    assert "asleep" in run("--udid", device.udid, "--host", "127.0.0.9", "info", code=1).stderr
    device.trusted = False
    assert "USB" in run("--udid", device.udid, "--host", address, "info", code=1).stderr


def test_the_address_of_another_device_is_refused(wifi_iphone: tuple[SimulatedIPhone, str]) -> None:
    device, address = wifi_iphone
    device.values["UniqueDeviceID"] = "00008110-OTHER"
    assert "USB" in run("--udid", device.udid, "--host", address, "info", code=1).stderr


def test_a_device_without_a_cable_and_a_pairing_is_not_searched(iphone: SimulatedIPhone) -> None:
    del iphone
    assert "not attached" in run("--udid", "unknown", "info", code=1).stderr

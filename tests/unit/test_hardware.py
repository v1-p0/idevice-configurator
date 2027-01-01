# ABOUTME: Unit tests for the parts of a device: the display, the chips, the cameras and the battery.
# ABOUTME: The answers have the form of a real iPhone 17 Pro. The serial numbers are not real.
from typing import Any

import pytest

from idevice_configurator import hardware
from idevice_configurator.details import Detail

PRODUCT: dict[str, Any] = {
    "oled-display": b"\x01\0\0\0",
    "raw-panel-serial-number": b"G9QXXPANELSERIAL+A+B123\0",
    "coverglass-serial-number": b"FXRGLASSSERIAL+99\0",
    "artwork-display-gamut": b"P3\0",
    "device-perf-memory-class": b"\x0c\0\0\0",
    "wifi-chipset": b"proxima\0",
    "baseband-chipset": b"mav25\0",
}
SCREEN = {"IOMFBDisplayRefresh": {"displayMinRefreshInterval": 71582788, "displayMaxRefreshInterval": 178956970}}


def values(found: list[Detail]) -> dict[str, str]:
    return {detail.name: detail.value for detail in found}


def test_the_parts_of_an_iphone_are_described() -> None:
    cores = {"p-core-count": b"\x02\0\0\0", "e-core-count": b"\x04\0\0\0"}
    disk = {"Model Number": "APPLE SSD AP0256Z", "Firmware Revision": "241.40.4", "Serial Number": "DISKSERIAL"}
    camera = {"BackCameraModuleSerialNumString": "CAMSERIAL", "BackDepthCameraExpected": True}
    found = hardware.describe(PRODUCT, SCREEN, cores, disk, camera)
    named = values(found)
    assert named["Panel maker"] == "Probably Samsung (code G9Q)"
    assert named["Panel type"] == "OLED"
    assert named["Refresh rate now"] == "24 to 60 Hz"
    assert named["Memory class"] == "12 GB"
    assert named["Processor cores"] == "2 fast, 4 efficient"
    assert named["Storage chip"] == "APPLE SSD AP0256Z"
    assert named["Modem chip"] == "mav25"
    assert named["LiDAR scanner"] == "Yes"
    private = {detail.value for detail in found if detail.private}
    assert private == {"G9QXXPANELSERIAL", "FXRGLASSSERIAL", "DISKSERIAL", "CAMSERIAL"}


@pytest.mark.parametrize(
    ("serial", "maker"),
    [
        (b"GH3X", "Probably LG (code GH3)"),
        (b"J5VX", "Probably BOE (code J5V)"),
        (b"ZZZX", "Not known (code ZZZ)"),
    ],
)
def test_the_maker_comes_from_the_code_in_the_serial_number(serial: bytes, maker: str) -> None:
    found = hardware.describe({"raw-panel-serial-number": serial}, {}, {}, {}, {})
    assert values(found)["Panel maker"] == maker


def test_a_device_without_these_answers_has_no_lines() -> None:
    assert hardware.describe({}, {}, {}, {}, {}) == []
    damaged = {"raw-panel-serial-number": b"\xff\xfe\0", "device-perf-memory-class": b"", "oled-display": 7}
    assert hardware.describe(damaged, {"IOMFBDisplayRefresh": {"displayMinRefreshInterval": 0}}, {}, {}, {}) == []


def test_the_power_of_a_charging_battery() -> None:
    answer = {
        "Voltage": 4319,
        "InstantAmperage": 1611,
        "BatteryData": {"AppleRawMaxCapacity": 4100, "DesignCapacity": 4252},
        "PowerTelemetryData": {"SystemPowerIn": 7588, "SystemLoad": 648},
        "AdapterDetails": {"AdapterVoltage": 5000, "Current": 3000, "Description": "pd charger"},
    }
    assert values(hardware.battery(answer)) == {
        "Battery power": "7.0 W in",
        "Used by the device": "0.6 W",
        "From the charger": "7.6 W",
        "Voltage": "4.32 V",
        "Current": "1611 mA",
        "Measured full capacity": "4100 mAh",
        "Design capacity": "4252 mAh",
        "Charger offers": "5.0 V, 3.00 A",
        "Charger type": "pd charger",
    }


def test_the_power_of_a_battery_without_a_charger() -> None:
    answer: dict[str, Any] = {
        "Voltage": 4000,
        "InstantAmperage": 2**64 - 500,
        "DesignCapacity": 3200,
        "AdapterDetails": {},
    }
    assert values(hardware.battery(answer)) == {
        "Battery power": "2.0 W out",
        "Voltage": "4.00 V",
        "Current": "-500 mA",
        "Design capacity": "3200 mAh",
    }
    assert hardware.battery({}) == []

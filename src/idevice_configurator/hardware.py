# ABOUTME: Describes the parts of a device for people: the display, the chips, the cameras and the power of the battery.
# ABOUTME: The device lists its parts in the I/O Registry. Not each device has all of them, so each can be missing.
from collections.abc import AsyncGenerator, Mapping
from typing import Any, cast

from pymobiledevice3.exceptions import PyMobileDevice3Exception
from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.diagnostics import DiagnosticsService

from idevice_configurator.details import Detail
from idevice_configurator.errors import LOST

Values = Mapping[str, Any]

# Apple does not publish these codes. People compared many devices, for example on https://sysdiagnose.space
# and in https://github.com/iDescriptor/iDescriptor/pull/161. The list has only the codes that both agree on.
PANEL_MAKERS = {
    "G9N": "Samsung",
    "G9P": "Samsung",
    "G9Q": "Samsung",
    "GH3": "LG",
    "GVC": "LG",
    "GVH": "LG",
    "J5V": "BOE",
}
# The name has the generation of the chip, for example 16 for the A19 Pro.
CAMERA_CLASSES = [f"AppleH{number}CamIn" for number in range(20, 9, -1)]
CAMERAS = {
    "BackCameraModuleSerialNumString": "Main camera",
    "BackSuperWideCameraModuleSerialNumString": "Ultra wide camera",
    "BackTeleCameraModuleSerialNumString": "Telephoto camera",
    "FrontCameraModuleSerialNumString": "Front camera",
    "FrontIRCameraModuleSerialNumString": "Face ID camera",
}
# The device gives the time between two pictures as a part of a second, with 32 bits after the point.
REFRESH_UNIT = 2**32


def _text(value: Any) -> str:
    """A text from the I/O Registry. Most are bytes with a zero at the end."""
    if isinstance(value, bytes):
        try:
            value = value.rstrip(b"\0").decode("ascii")
        except UnicodeDecodeError:
            return ""
    return value.strip() if isinstance(value, str) and value.isprintable() else ""


def _number(value: Any) -> int:
    if isinstance(value, bytes) and len(value) in (4, 8):
        return int.from_bytes(value, "little")
    return value if isinstance(value, int) else 0


def _part(values: Values, name: str) -> Values:
    found = values.get(name)
    return cast(Values, found) if isinstance(found, dict) else {}


def _refresh_rate(screen: Values) -> str:
    times = _part(screen, "IOMFBDisplayRefresh")
    shortest, longest = _number(times.get("displayMinRefreshInterval")), _number(times.get("displayMaxRefreshInterval"))
    if shortest <= 0 or longest <= 0:
        return ""
    low, high = round(REFRESH_UNIT / longest), round(REFRESH_UNIT / shortest)
    return f"{high} Hz" if low == high else f"{low} to {high} Hz"


def describe(product: Values, screen: Values, cores: Values, disk: Values, camera: Values) -> list[Detail]:
    # The serial number of the display has the numbers of its parts after a plus sign.
    panel, glass = (
        _text(product.get(key)).partition("+")[0] for key in ("raw-panel-serial-number", "coverglass-serial-number")
    )
    code = panel[:3]
    maker = f"Probably {PANEL_MAKERS[code]}" if code in PANEL_MAKERS else "Not known"
    fast, efficient = _number(cores.get("p-core-count")), _number(cores.get("e-core-count"))
    processor = f"{fast} fast, {efficient} efficient" if fast and efficient else ""
    lidar = "Yes" if camera.get("BackDepthCameraExpected") else ""
    memory = _number(product.get("device-perf-memory-class"))
    rows = [
        ("Display", "Panel maker", "panel-maker", f"{maker} (code {code})" if code else "", False),
        ("Display", "Panel type", "oled-display", "OLED" if _number(product.get("oled-display")) == 1 else "", False),
        ("Display", "Refresh rate now", "IOMFBDisplayRefresh", _refresh_rate(screen), False),
        ("Display", "Colors", "artwork-display-gamut", _text(product.get("artwork-display-gamut")), False),
        ("Display", "Panel serial number", "raw-panel-serial-number", panel, True),
        ("Display", "Cover glass serial number", "coverglass-serial-number", glass, True),
        ("Parts", "Processor cores", "cpus", processor, False),
        ("Parts", "Memory class", "device-perf-memory-class", f"{memory} GB" if memory else "", False),
        ("Parts", "Storage chip", "Model Number", _text(disk.get("Model Number")), False),
        ("Parts", "Storage chip firmware", "Firmware Revision", _text(disk.get("Firmware Revision")), False),
        ("Parts", "Storage chip serial number", "Serial Number", _text(disk.get("Serial Number")), True),
        ("Parts", "Wi-Fi chip", "wifi-chipset", _text(product.get("wifi-chipset")), False),
        ("Parts", "Modem chip", "baseband-chipset", _text(product.get("baseband-chipset")), False),
        ("Parts", "Camera firmware", "ISPFirmwareVersion", _text(camera.get("ISPFirmwareVersion")), False),
        ("Parts", "LiDAR scanner", "BackDepthCameraExpected", lidar, False),
        *(("Parts", f"{name} serial number", key, _text(camera.get(key)), True) for key, name in CAMERAS.items()),
    ]  # fmt: skip
    return [Detail(*row) for row in rows if row[3]]


async def read(lockdown: LockdownClient) -> list[Detail]:
    async with DiagnosticsService(lockdown) as service:

        async def ask(**which: str) -> Values:
            try:
                return await service.ioregistry(**which) or {}
            except PyMobileDevice3Exception as error:
                if isinstance(error, LOST):
                    raise
                return {}  # this device does not have the part

        camera: Values = {}
        for name in CAMERA_CLASSES:
            if camera := await ask(ioclass=name):
                break
        return describe(
            await ask(name="product"),
            await ask(ioclass="AppleCLCD2"),
            await ask(name="cpus"),
            await ask(ioclass="IONVMeController"),
            camera,
        )


def battery(values: Values) -> list[Detail]:
    """The live values of the battery. iOS measures them again about every 20 seconds."""
    inside, power, charger = (_part(values, name) for name in ("BatteryData", "PowerTelemetryData", "AdapterDetails"))
    voltage, current = _number(values.get("Voltage")), _number(values.get("InstantAmperage"))
    if current >= 2**63:  # the device writes a negative current as a large number
        current -= 2**64
    # Newer versions of iOS have the capacities only in the inner part.
    full, design = (_number(values.get(name) or inside.get(name)) for name in ("AppleRawMaxCapacity", "DesignCapacity"))
    watts = voltage * current / 1e6
    used, taken = _number(power.get("SystemLoad")), _number(power.get("SystemPowerIn"))
    offered, amperes = _number(charger.get("AdapterVoltage")), _number(charger.get("Current"))
    rows = [
        ("Battery power", "power", f"{abs(watts):.1f} W {'in' if watts > 0 else 'out'}" if watts else ""),
        ("Used by the device", "SystemLoad", f"{used / 1000:.1f} W" if used > 0 else ""),
        ("From the charger", "SystemPowerIn", f"{taken / 1000:.1f} W" if taken > 0 else ""),
        ("Voltage", "Voltage", f"{voltage / 1000:.2f} V" if voltage else ""),
        ("Current", "InstantAmperage", f"{current} mA" if voltage else ""),
        ("Measured full capacity", "AppleRawMaxCapacity", f"{full} mAh" if full else ""),
        ("Design capacity", "DesignCapacity", f"{design} mAh" if design else ""),
        ("Charger offers", "charger", f"{offered / 1000:.1f} V, {amperes / 1000:.2f} A" if offered and amperes else ""),
        ("Charger type", "Description", _text(charger.get("Description"))),
    ]
    return [Detail("Battery", name, key, value) for name, key, value in rows if value]


async def watch_battery(lockdown: LockdownClient) -> AsyncGenerator[list[Detail]]:
    """The values now, and again each time the caller asks. One connection is enough, because iOS delays new ones."""
    async with DiagnosticsService(lockdown) as service:
        while True:
            yield battery(await service.get_battery() or {})

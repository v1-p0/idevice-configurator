# ABOUTME: Collects the technical details of a device, of its backup on this computer and of this program.
# ABOUTME: It only reads. A value that it does not know counts as private, because people share these lists.
import os
import platform
import re
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, cast

from pymobiledevice3.exceptions import LockdownError
from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.diagnostics import DiagnosticsService

from idevice_configurator.backup_reader import read_plist
from idevice_configurator.errors import LOST, REPORTED, SupervisorError

# The groups, in the order of the list. "Connection", "App" and "Recent actions" come from the program.
GROUPS = (
    "Connection",
    "Device",
    "Display",
    "Parts",
    "Radio",
    "Battery",
    "Storage",
    "Security",
    "Backup",
    "App",
    "Recent actions",
)

# The names of the values that people know, and that do not identify a device or a person.
KNOWN = {
    "Device": {
        "ProductType": "Model code",
        "ProductVersion": "iOS version",
        "ProductVersionExtra": "iOS version, security part",
        "BuildVersion": "iOS build",
        "SupplementalBuildVersion": "iOS build, security part",
        "HumanReadableProductVersionString": "iOS version, full",
        "ProductName": "System",
        "DeviceClass": "Type",
        "HardwareModel": "Board",
        "HardwarePlatform": "Chip platform",
        "BoardId": "Board number",
        "ChipID": "Chip number",
        "CPUArchitecture": "Processor type",
        "ModelNumber": "Sales model",
        "RegionInfo": "Sales region",
        "RegulatoryModelNumber": "Regulatory model",
        "FirmwareVersion": "Boot firmware",
        "PartitionType": "Partitions",
        "ProtocolVersion": "Protocol",
        "DeviceColor": "Color",
        "DeviceEnclosureColor": "Enclosure color",
        "ActivationState": "Activation",
        "BrickState": "Needs activation",
        "HostAttached": "Computer attached",
        "Uses24HourClock": "24-hour clock",
        "Language": "Language",
        "Locale": "Region format",
        "Keyboard": "Keyboard",
        "SupportedDeviceFamilies": "Types of apps that run",
        "SupportedLanguages": "Languages of iOS",
        "SupportedLocales": "Region formats of iOS",
        "SupportedKeyboards": "Keyboards of iOS",
    },
    "Radio": {
        "BasebandVersion": "Modem firmware",
        "BasebandStatus": "Modem state",
        "BasebandChipID": "Modem chip number",
        "BasebandRegionSKU": "Modem region",
        "TelephonyCapability": "Can make calls",
        "SIMStatus": "SIM state",
        "SIMTrayStatus": "SIM tray",
        "kCTPostponementStatus": "Carrier activation",
        "BasebandActivationTicketVersion": "Modem activation version",
        "SIM1IsEmbedded": "First SIM is an eSIM",
        "SIM2IsEmbedded": "Second SIM is an eSIM",
    },
    "Battery": {
        "CurrentCapacity": "Charge",
        "BatteryCurrentCapacity": "Charge in percent",
        "DesignCapacity": "Design capacity",
        "FullChargeCapacity": "Full capacity",
        "NominalChargeCapacity": "Nominal capacity",
        "AppleRawMaxCapacity": "Measured full capacity",
        "AppleRawCurrentCapacity": "Measured charge",
        "CycleCount": "Charge cycles",
        "Voltage": "Voltage",
        "InstantAmperage": "Current",
        "Amperage": "Average current",
        "Temperature": "Temperature",
        "IsCharging": "Charging",
        "FullyCharged": "Fully charged",
        "ExternalConnected": "Charger connected",
        "AdapterDetails.Watts": "Charger power",
        "AdapterDetails.Description": "Charger type",
        "AdapterDetails.AdapterVoltage": "Charger voltage",
        "AdapterDetails.Current": "Charger current",
        "AdapterDetails.IsWireless": "Wireless charger",
        "BootVoltage": "Voltage at the start",
        "AtCriticalLevel": "Almost empty",
        "TimeRemaining": "Minutes remaining",
    },
    "Storage": {
        "TotalDiskCapacity": "Storage chip",
        "TotalDataCapacity": "Space for data",
        "AmountDataAvailable": "Free now",
        "TotalDataAvailable": "Free, with what iOS can empty",
        "AmountDataReserved": "Reserved by iOS",
        "TotalSystemCapacity": "Space for iOS",
        "TotalSystemAvailable": "Free in the space for iOS",
        "PhotoUsage": "Photos",
        "CameraUsage": "Camera",
        "MediaCacheUsage": "Media cache",
        "WebAppCacheUsage": "Web app cache",
        "VoicemailUsage": "Voicemail",
        "NotesUsage": "Notes",
        "CalendarUsage": "Calendar",
        "AmountRestoreAvailable": "Free for a restore",
    },
    "Security": {
        "PasswordProtected": "Passcode set",
        "TrustedHostAttached": "Trusted computer attached",
        "ProductionSOC": "Production chip",
        "CertificateSecurityMode": "Secure boot",
        "EffectiveSecurityModeAp": "Secure boot of the processor",
        "EffectiveSecurityModeSEP": "Secure boot of the Secure Enclave",
        "WillEncrypt": "Encrypts its backups",
        "IsAssociated": "Find My",
        "DeveloperModeStatus": "Developer mode",
        "EnableWifiConnections": "Connections by Wi-Fi allowed",
        "SupportsWifiSyncing": "Can connect by Wi-Fi",
        "CloudBackupEnabled": "iCloud backup",
        "RequiresEncryption": "Must encrypt its backups",
    },
}
PRIVATE = {
    "Device": {
        "DeviceName": "Name",
        "SerialNumber": "Serial number",
        "UniqueDeviceID": "UDID",
        "UniqueChipID": "ECID",
        "DieID": "Die number",
        "MLBSerialNumber": "Serial number of the main board",
        "TimeZone": "Time zone",
    },
    "Radio": {
        "WiFiAddress": "Wi-Fi address",
        "BluetoothAddress": "Bluetooth address",
        "EthernetAddress": "Ethernet address",
        "PhoneNumber": "Phone number",
        "InternationalMobileEquipmentIdentity": "IMEI",
        "InternationalMobileEquipmentIdentity2": "IMEI of the second line",
        "MobileEquipmentIdentifier": "MEID",
        "InternationalMobileSubscriberIdentity": "Number of the subscriber (IMSI)",
        "IntegratedCircuitCardIdentity": "Number of the SIM (ICCID)",
    },
}

RADIO = re.compile(r"^(Baseband|SIM|Carrier|WiFi|Bluetooth|Ethernet|Mobile|International|IntegratedCircuit|Phone|kCT)")
IDENTIFYING = re.compile(r"serial|address|identi|unique|uuid|udid|imei|meid|imsi|iccid|phone|name|token|\bID$", re.I)
UNITS = {
    "Voltage": "mV",
    "AdapterVoltage": "mV",
    "BootVoltage": "mV",
    "AppleRawBatteryVoltage": "mV",
    "Amperage": "mA",
    "Current": "mA",
    "InstantAmperage": "mA",
    "DesignCapacity": "mAh",
    "FullChargeCapacity": "mAh",
    "NominalChargeCapacity": "mAh",
    "AppleRawMaxCapacity": "mAh",
    "AppleRawCurrentCapacity": "mAh",
    "Watts": "W",
}
SHORT_BYTES = 32

# The other parts of the device that answer the same question. iOS does not give all of them on each device.
DOMAINS = {
    "com.apple.international": "Device",
    "com.apple.mobile.battery": "Battery",
    "com.apple.disk_usage": "Storage",
    "com.apple.disk_usage.factory": "Storage",
    "com.apple.mobile.wireless_lockdown": "Security",
    "com.apple.mobile.backup": "Security",
    "com.apple.fmip": "Security",
    "com.apple.security.mac.amfi": "Security",
}
COUNTERS = ("Battery", "Storage")


@dataclass(frozen=True)
class Detail:
    group: str
    name: str
    key: str  # the name that iOS uses
    value: str
    private: bool = False


def _flatten(key: str, value: Any) -> Iterator[tuple[str, Any]]:
    """One entry for each value inside. A list of plain values stays one entry."""
    if isinstance(value, dict) and value:
        for name, item in cast(dict[str, Any], value).items():
            yield from _flatten(f"{key}.{name}" if key else str(name), item)
    elif isinstance(value, list) and any(isinstance(item, dict | list) for item in cast(list[Any], value)):
        for index, item in enumerate(cast(list[Any], value)):
            yield from _flatten(f"{key}.{index}", item)
    else:
        yield key, value


def _text(key: str, value: Any, group: str) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, bytes):
        return value.hex() if 0 < len(value) <= SHORT_BYTES else f"{len(value)} bytes"
    if isinstance(value, list):
        return ", ".join(_text(key, item, group) for item in cast(list[Any], value)) or "empty"
    if isinstance(value, int):
        name = key.rpartition(".")[2]
        if name == "Temperature":
            return f"{value / 100:.1f} °C"
        if name in UNITS:
            # The device writes a negative current as a large number.
            return f"{value - 2**64 if value >= 2**63 else value} {UNITS[name]}"
        if group == "Storage" and value >= 1_000_000:
            return f"{value / 1e9:.1f} GB ({value})"
    return "empty" if value in ({}, "") else str(value)


def _place(key: str, group: str) -> tuple[str, str, bool | None]:
    """The group, the name, and if the value is private. The last is unknown for a name that is not in the lists."""
    for names, private in ((KNOWN, False), (PRIVATE, True)):
        for place in (group, *names):
            if name := names.get(place, {}).get(key):
                return place, name, private
    return "Radio" if group == "Device" and RADIO.match(key) else group, key, None


def describe_values(values: dict[str, Any], group: str, *, counters: bool = False) -> list[Detail]:
    """With `counters`, the numbers in `values` only measure something, so an unknown one is not private."""
    found: list[Detail] = []
    for key, value in _flatten("", values) if values else ():
        place, name, private = _place(key, group)
        if private is None:
            harmless = isinstance(value, bool) or (counters and isinstance(value, int | float | list))
            private = IDENTIFYING.search(key) is not None or not harmless
        found.append(Detail(place, name, key, _text(key, value, place), private))
    return found


async def device(lockdown: LockdownClient) -> list[Detail]:
    """All that the device tells about itself. It leaves out the parts that this device does not have."""
    found = describe_values(await lockdown.get_value() or {}, "Device")
    for domain, group in DOMAINS.items():
        try:
            values = await lockdown.get_value(domain=domain)
        except LockdownError:
            continue
        if isinstance(values, dict):
            found += describe_values(cast(dict[str, Any], values), group, counters=group in COUNTERS)
    try:
        async with DiagnosticsService(lockdown) as service:
            battery = await service.get_battery()
    except REPORTED as error:
        if isinstance(error, LOST):
            raise
        battery = None
    found += describe_values(battery or {}, "Battery", counters=True)
    # Two parts can give the same value.
    return list({(detail.group, detail.key): detail for detail in found}.values())


def in_order(found: list[Detail]) -> list[Detail]:
    """By group, and first the values with a name that people know."""
    ranks = {
        key: rank
        for names in (KNOWN, PRIVATE)
        for group in names.values()
        for rank, key in enumerate(group)
    }  # fmt: skip
    program = ("Connection", "Display", "Parts", "Backup", "App", "Recent actions")  # these are in their order already

    def place(detail: Detail) -> tuple[int, int, str]:
        if detail.group in program:
            return GROUPS.index(detail.group), 0, ""
        return GROUPS.index(detail.group), ranks.get(detail.key, len(ranks)), detail.key.casefold()

    return sorted(found, key=place)


def _key_iterations(bag: bytes) -> str:
    """How often the password is hashed. More makes it slower to guess. The bag has a tag, a size and data, again."""
    numbers: dict[bytes, int] = {}
    position = 0
    while position + 8 <= len(bag):
        tag, size = struct.unpack_from(">4sI", bag, position)
        if tag in (b"DPIC", b"ITER") and size == 4 and position + 12 <= len(bag):
            (numbers[tag],) = struct.unpack_from(">I", bag, position + 8)
        position += 8 + size
    return " and ".join(str(numbers[tag]) for tag in (b"DPIC", b"ITER") if tag in numbers)


def _read(file: Path) -> dict[str, Any]:
    try:
        return read_plist(file)
    except OSError, SupervisorError:
        return {}


def backup(directory: Path) -> list[Detail]:
    """The files of a large backup need about a second. The description leaves out what identifies the device."""
    if not directory.is_dir():
        return []
    manifest, status = _read(directory / "Manifest.plist"), _read(directory / "Status.plist")
    bag = manifest.get("BackupKeyBag")
    values = {
        "Format": manifest.get("Version"),
        "Encrypted": manifest.get("IsEncrypted"),
        "Passcode set at the backup": manifest.get("WasPasscodeSet"),
        "Key iterations": _key_iterations(bag) if isinstance(bag, bytes) else None,
        "Last status": status.get("SnapshotState"),
        "Last change": status.get("Date"),
        "Full backup": status.get("IsFullBackup"),
    }
    files = size = 0
    for folder, _, names in os.walk(directory):
        for name in names:
            try:
                size += os.stat(os.path.join(folder, name)).st_size
            except FileNotFoundError:  # a running backup moves its files
                continue
            files += 1
    shown = {name: _text(name, value, "Backup") for name, value in values.items() if value not in (None, "")}
    shown |= {"Files on this computer": str(files), "Size on this computer": f"{size / 1e9:.1f} GB ({size})"}
    return [Detail("Backup", name, name, value) for name, value in shown.items()]


def versions() -> list[Detail]:
    names = ("idevice-configurator", "pymobiledevice3", "pyiosbackup", "cryptography", "PySide6-Essentials")
    found: dict[str, str] = {}
    for name in names:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    found |= {"Python": platform.python_version(), "System": f"{platform.system()} {platform.release()}"}
    return [Detail("App", name, name, value) for name, value in found.items()]

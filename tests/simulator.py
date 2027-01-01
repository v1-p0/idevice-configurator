# ABOUTME: Simulated iPhone: a usbmuxd socket that speaks the real wire protocols of the device services.
# ABOUTME: Tests point USBMUXD_SOCKET_ADDRESS at it, so the CLI under test runs unmodified and without hardware.
"""It covers what the CLI uses, without TLS. It cannot prove how real iOS reacts."""

import contextlib
import os
import plistlib
import shutil
import socket
import socketserver
import struct
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

LOCKDOWN_PORT = 62078
MUX_HEADER = struct.Struct("<IIII")
MUX_PLIST = 8
AFC_HEADER = struct.Struct("<8sQQQQ")
AFC_MAGIC = b"CFA6LPAA"
CHALLENGE = b"simulated-challenge"

# The service of Apple on Windows listens on a port. Tests on other systems can select that too.
USE_PORT = sys.platform == "win32" or "SIMULATE_USBMUXD_PORT" in os.environ

Plist = dict[str, Any]


def _recv_exactly(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError
        data += chunk
    return data


def _recv_plist(sock: socket.socket) -> Any:
    (size,) = struct.unpack(">I", _recv_exactly(sock, 4))
    return plistlib.loads(_recv_exactly(sock, size))


def _send_plist(sock: socket.socket, value: Any) -> None:
    data = plistlib.dumps(value)
    sock.sendall(struct.pack(">I", len(data)) + data)


def _send_text(sock: socket.socket, text: str) -> None:
    sock.sendall(struct.pack(">I", len(text.encode())) + text.encode())


# A device can have a colon in the name of a file, and Windows cannot. This character stands for it in `media`.
COLON = "\uf03a"


class SimulatedIPhone:
    """State and service handlers of one device."""

    def __init__(self, root: Path, udid: str = "00008110-000A1B2C3D4E5F60", trusted: bool = True) -> None:
        self.udid = udid
        self.trusted = trusted
        self.media = root / f"media-{udid}"
        self.unreadable: set[str] = set()  # names of files that the device lists but refuses to open
        self.media.mkdir()
        self.crashes = root / f"crashes-{udid}"
        self.crashes.mkdir()
        self.containers = root / f"containers-{udid}"
        self.power_requests: list[str] = []
        self.log_lines = ["kernel: first line", "SpringBoard: second line"]
        self.home_screen: list[Any] = [[{"bundleIdentifier": "com.apple.Preferences"}]]
        self.backup_source = root / f"backup-source-{udid}"
        self.cloud_configuration: Plist | None = None
        self.setup_done = False
        self.activation_state = "Activated"
        self.find_my: bool | None = False  # None: the device does not answer
        self.battery_level = 81
        self.erased = False
        self.profiles: dict[str, Plist] = {}
        self.prompted_installs = 0
        self.restore_options: Plist | None = None
        self.restored_manifest = b""
        self.restored_database = b""
        self.developer_mode = True
        self.developer_mode_revealed = False
        self.image_mounted = True
        self.screen = b"\x89PNG\r\n\x1a\nscreen"
        self.backup_passwords: list[tuple[str, str]] = []
        self.will_encrypt = False
        self.wifi_connections = False
        self.passcode_set = False
        self.unlock_token = b"unlock-token"
        self.wallpapers: list[tuple[int, bytes]] = []
        self.provisioning: dict[str, bytes] = {}
        self.icons: dict[str, bytes] = {}
        # A real iPhone gives a much larger number for TotalDataAvailable than its file system has free.
        self.storage: Plist = {
            "TotalDataCapacity": 128_000_000_000,
            "TotalDataAvailable": 64_000_000_000,
            "AmountDataAvailable": 32_000_000_000,
        }
        self.storage_types: Plist = {"PhotoUsage": 40_000_000_000, "CameraUsage": 40_000_000_000}
        # The answers for a whole domain. The other domains below answer only for one key.
        self.domains: dict[str, Plist] = {
            "com.apple.international": {"Language": "en"},
            "com.apple.mobile.battery": {"BatteryCurrentCapacity": 81},
            "com.apple.mobile.wireless_lockdown": {"EnableWifiConnections": False},
            "com.apple.mobile.backup": {"WillEncrypt": False},
            "com.apple.fmip": {"IsAssociated": False},
            "com.apple.security.mac.amfi": {"DeveloperModeStatus": True},
        }
        # The answers of the I/O Registry, by the name or the class of the entry.
        self.registry: dict[str, Plist] = {}
        self.lock_screen: bytes | None = None
        self.contacts: dict[str, Plist] = {}
        self.contacts_refusal: str | None = None
        self.heartbeats = 0
        self.assertions: list[Plist] = []
        self.awake = 0  # the number of open connections that keep the device awake
        self.hold_backup = False
        self.locked = False
        self.backup_disconnected = False
        self.apps: dict[str, Plist] = {
            "com.example.notes": {
                "CFBundleIdentifier": "com.example.notes",
                "CFBundleDisplayName": "Notes Example",
                "CFBundleShortVersionString": "1.2",
                "StaticDiskUsage": 1_500_000_000,
                "DynamicDiskUsage": 500_000_000,
                "ApplicationType": "User",
            },
            "com.apple.Preferences": {
                "CFBundleIdentifier": "com.apple.Preferences",
                "CFBundleDisplayName": "Settings",
                "CFBundleShortVersionString": "1.0",
                "ApplicationType": "System",
            },
        }
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.values: Plist = {
            "UniqueDeviceID": udid,
            "UniqueChipID": 1234,
            "DeviceName": "Test iPhone",
            "DeviceClass": "iPhone",
            "ProductType": "iPhone14,5",
            "ProductVersion": "18.5",
            "BuildVersion": "22F76",
            "SerialNumber": "TESTSERIAL",
            "WiFiAddress": "00:00:00:00:00:00",
            "DevicePublicKey": key.public_key().public_bytes(Encoding.PEM, PublicFormat.PKCS1),
        }
        self.services: dict[str, Callable[[socket.socket], None]] = {
            "com.apple.mobile.MCInstall": self.serve_mcinstall,
            "com.apple.afc": self.serve_afc,
            "com.apple.mobile.installation_proxy": self.serve_installation_proxy,
            "com.apple.mobile.notification_proxy": self.serve_ignoring,
            "com.apple.springboardservices": self.serve_springboard,
            "com.apple.mobile.diagnostics_relay": self.serve_diagnostics,
            "com.apple.syslog_relay": self.serve_log,
            "com.apple.crashreportcopymobile": self.serve_crashes,
            "com.apple.crashreportmover": self.serve_crash_mover,
            "com.apple.mobile.house_arrest": self.serve_house_arrest,
            "com.apple.mobilebackup2": self.serve_backup,
            "com.apple.mobile.heartbeat": self.serve_heartbeat,
            "com.apple.mobile.assertion_agent": self.serve_assertions,
            "com.apple.mobilesync": self.serve_contacts,
            "com.apple.misagent": self.serve_provisioning,
            "com.apple.mobile.mobile_image_mounter": self.serve_image_mounter,
            "com.apple.amfi.lockdown": self.serve_developer_mode,
            "com.apple.mobile.screenshotr": self.serve_screen,
        }
        # A test can remove a service while the app connects to another one, so the ports must not move.
        # Windows and Linux give the ports from 32768 to other programs, so these are lower.
        self.ports = {name: 20000 + index for index, name in enumerate(self.services)}

    @property
    def supervisor_certificates(self) -> list[bytes]:
        return (self.cloud_configuration or {}).get("SupervisorHostCertificates", [])

    def connect(self, port: int) -> Callable[[socket.socket], None]:
        if port == LOCKDOWN_PORT:
            return self.serve_lockdown
        name = next(name for name, number in self.ports.items() if number == port)
        if name not in self.services:
            raise ConnectionRefusedError(name)
        return self.services[name]

    def serve_ignoring(self, sock: socket.socket) -> None:
        while True:
            _recv_plist(sock)

    def serve_heartbeat(self, sock: socket.socket) -> None:
        _send_plist(sock, {"Command": "Marco", "Interval": 10})
        assert _recv_plist(sock) == {"Command": "Polo"}
        self.heartbeats += 1
        self.serve_ignoring(sock)

    def serve_assertions(self, sock: socket.socket) -> None:
        request = _recv_plist(sock)
        self.assertions.append(request)
        _send_plist(sock, {"Status": "Success"})
        self.awake += 1
        try:
            self.serve_ignoring(sock)
        finally:
            self.awake -= 1

    # lockdownd

    def serve_lockdown(self, sock: socket.socket) -> None:
        while True:
            request = _recv_plist(sock)
            _send_plist(sock, {"Request": request["Request"], **self.answer_lockdown(request)})

    def answer_lockdown(self, request: Plist) -> Plist:
        match request["Request"]:
            case "QueryType":
                return {"Type": "com.apple.mobile.lockdown"}
            case "GetValue":
                return self.answer_get_value(request)
            case "SetValue" if request.get("Domain") == "com.apple.mobile.wireless_lockdown":
                self.wifi_connections = request["Value"]
                return {}
            case "SetValue":
                self.values[request["Key"]] = request["Value"]
                return {}
            case "StartSession":
                if not self.trusted:
                    return {"Error": "InvalidHostID"}
                return {"SessionID": "session", "EnableSessionSSL": False}
            case "StartService":
                hidden = request["Service"] == "com.apple.mobile.screenshotr" and not self.image_mounted
                if request["Service"] not in self.services or hidden:
                    return {"Error": "InvalidService"}
                return {"Port": self.ports[request["Service"]]}
            case "Pair":
                return self.answer_pair(request["PairingOptions"])
            case other:
                raise AssertionError(f"unexpected lockdown request {other}")

    def answer_get_value(self, request: Plist) -> Plist:
        key = request.get("Key")
        if key is None and (domain := request.get("Domain")) in self.domains:
            return {"Value": self.domains[domain]}
        if request.get("Domain") == "com.apple.mobile.backup" and key == "WillEncrypt":
            return {"Value": self.will_encrypt}
        if request.get("Domain") == "com.apple.mobile.wireless_lockdown":
            return {"Value": self.wifi_connections}
        if request.get("Domain") == "com.apple.disk_usage":
            return {"Value": self.storage}
        if request.get("Domain") == "com.apple.disk_usage.factory":
            return {"Value": self.storage | self.storage_types}
        if request.get("Domain") == "com.apple.security.mac.amfi":
            return {"Value": self.developer_mode}
        if request.get("Domain") == "com.apple.fmip":
            return {"Error": "MissingValue"} if self.find_my is None else {"Value": self.find_my}
        if key == "ActivationState":
            return {"Value": self.activation_state}
        if key is None:
            return {"Value": self.values}
        return {"Value": self.values[key]} if key in self.values else {"Error": "MissingValue"}

    def answer_pair(self, options: Plist) -> Plist:
        if "SupervisorCertificate" in options:
            if options["SupervisorCertificate"] not in self.supervisor_certificates:
                return {"Error": "UserDeniedPairing"}
            return {"Error": "MCChallengeRequired", "ExtendedResponse": {"PairingChallenge": CHALLENGE}}
        if CHALLENGE in options.get("ChallengeResponse", b""):
            self.trusted = True
            return {"EscrowBag": b"escrow"}
        return {"Error": "UserDeniedPairing"}

    # configuration profiles and supervision

    def serve_mcinstall(self, sock: socket.socket) -> None:
        escalated = False
        while True:
            request = _recv_plist(sock)
            kind = request["RequestType"]
            answer: Plist = {}
            error = ""
            match kind:
                case "Escalate":
                    if request["SupervisorCertificate"] in self.supervisor_certificates:
                        answer = {"Challenge": CHALLENGE}
                    else:
                        error = "UnknownSupervisor"
                case "EscalateResponse":
                    escalated = CHALLENGE in request["SignedRequest"]
                case "ProceedWithKeybagMigration":
                    pass
                case "GetCloudConfiguration":
                    if self.cloud_configuration is not None:
                        answer = {"CloudConfiguration": self.cloud_configuration}
                case "SetCloudConfiguration":
                    if self.setup_done or self.cloud_configuration is not None:
                        chain = [{"ErrorCode": 14002, "ErrorDomain": "MCCloudConfigErrorDomain"}]
                        _send_plist(sock, {"Status": "Error", "ErrorChain": chain})
                        continue
                    self.cloud_configuration = request["CloudConfiguration"]
                case "GetProfileList":
                    answer = {
                        "OrderedIdentifiers": list(self.profiles),
                        "ProfileMetadata": {
                            name: {
                                "PayloadUUID": profile["PayloadUUID"],
                                "PayloadVersion": profile["PayloadVersion"],
                                "PayloadDisplayName": profile["PayloadDisplayName"],
                                "PayloadOrganization": profile.get("PayloadOrganization", ""),
                            }
                            for name, profile in self.profiles.items()
                        },
                    }
                case "InstallProfile" | "InstallProfileSilent":
                    if kind == "InstallProfileSilent" and not escalated:
                        error = "NotEscalated"
                    else:
                        profile = plistlib.loads(request["Payload"])
                        self.profiles[profile["PayloadIdentifier"]] = profile
                        self.prompted_installs += kind == "InstallProfile"
                case "RemoveProfile":
                    del self.profiles[plistlib.loads(request["ProfileIdentifier"])["PayloadIdentifier"]]
                case "RequestUnlockToken" | "ClearPasscode" if not escalated:
                    error = "NotEscalated"
                case "RequestUnlockToken" if self.passcode_set:
                    chain = [{"ErrorCode": 37002, "ErrorDomain": "DMCKeybagErrorDomain"}]
                    _send_plist(sock, {"Status": "Error", "ErrorChain": chain})
                    continue
                case "RequestUnlockToken":
                    answer = {"UnlockToken": self.unlock_token}
                case "ClearPasscode" if request["UnlockToken"] == self.unlock_token:
                    self.passcode_set = False
                case "ClearPasscode":
                    error = "WrongToken"
                case "Settings":
                    (setting,) = request["Settings"]
                    assert setting["Item"] == "Wallpaper"
                    if escalated:
                        self.wallpapers.append((setting["Where"], setting["Image"]))
                        answer = {"Settings": [{"Item": "Wallpaper", "Status": "Acknowledged"}]}
                    else:
                        error = "NotEscalated"
                case "EraseDevice":
                    self.erased = True
                    self.setup_done = False
                    self.cloud_configuration = None
                    self.profiles = {}
                    return
                case _:
                    raise AssertionError(f"unexpected MCInstall request {kind}")
            _send_plist(sock, {"Status": "Error", "Error": error} if error else {"Status": "Acknowledged", **answer})

    # files

    def serve_afc(self, sock: socket.socket) -> None:
        self.serve_folder(sock, self.media)

    def serve_folder(self, sock: socket.socket, root: Path) -> None:
        handles: dict[int, Any] = {}
        try:
            while True:
                _, entire, _, number, opcode = AFC_HEADER.unpack(_recv_exactly(sock, AFC_HEADER.size))
                data = _recv_exactly(sock, entire - AFC_HEADER.size)
                status, reply = self.answer_afc(opcode, data, handles, root)
                operation = 2 if reply is not None else 1
                body = reply if reply is not None else struct.pack("<Q", status)
                size = AFC_HEADER.size + len(body)
                sock.sendall(AFC_HEADER.pack(AFC_MAGIC, size, size, number, operation) + body)
        finally:
            for handle in handles.values():
                handle.close()

    def local(self, root: Path, name: bytes) -> Path:
        return root / name.rstrip(b"\0").decode().lstrip("/").replace(":", COLON)

    def answer_afc(self, opcode: int, data: bytes, handles: dict[int, Any], root: Path) -> tuple[int, bytes | None]:
        not_found, permission_denied, dir_not_empty = 8, 10, 33
        match opcode:
            case 0x03:
                path = self.local(root, data)
                if not path.is_dir():
                    return not_found, None
                names = [".", "..", *sorted(entry.name.replace(COLON, ":") for entry in path.iterdir())]
                return 0, b"".join(name.encode() + b"\0" for name in names)
            case 0x0A:
                path = self.local(root, data)
                if not path.exists():
                    return not_found, None
                stat = path.stat()
                info = {
                    "st_size": stat.st_size,
                    "st_blocks": -(-stat.st_size // 512),
                    "st_nlink": stat.st_nlink,
                    "st_ifmt": "S_IFDIR" if path.is_dir() else "S_IFREG",
                    "st_mtime": stat.st_mtime_ns,
                    "st_birthtime": stat.st_mtime_ns,
                }
                return 0, b"".join(f"{key}\0{value}\0".encode() for key, value in info.items())
            case 0x09:
                self.local(root, data).mkdir(parents=True, exist_ok=True)
            case 0x08 | 0x22:
                path = self.local(root, data)
                if not path.exists():
                    return not_found, None
                if path.is_file():
                    path.unlink()
                elif opcode == 0x22:
                    shutil.rmtree(path)
                elif any(path.iterdir()):
                    return dir_not_empty, None
                else:
                    path.rmdir()
            case 0x0D:
                (mode,) = struct.unpack_from("<Q", data)
                path = self.local(root, data[8:])
                if mode == 1 and not path.is_file():
                    return not_found, None
                if path.name in self.unreadable:
                    return permission_denied, None
                if mode == 2:
                    path.touch()
                number = len(handles) + 1
                handles[number] = path.open({1: "rb", 2: "r+b", 3: "wb"}[mode])
                return 0, struct.pack("<Q", number)
            case 0x0F:
                number, size = struct.unpack("<QQ", data)
                return 0, handles[number].read(size)
            case 0x10:
                handles[struct.unpack_from("<Q", data)[0]].write(data[8:])
            case 0x18:
                source, target = (self.local(root, name) for name in data.split(b"\0")[:2])
                if not source.exists():
                    return not_found, None
                source.replace(target)  # like the device, this replaces a file
            case 0x14:
                handles[struct.unpack("<Q", data)[0]].close()
            case 0x1B:
                pass
            case _:
                raise AssertionError(f"unexpected AFC operation {opcode:#x}")
        return 0, None

    def serve_crashes(self, sock: socket.socket) -> None:
        self.serve_folder(sock, self.crashes)

    def serve_crash_mover(self, sock: socket.socket) -> None:
        (self.crashes / "pending.ips").write_text("crash")
        sock.sendall(b"ping\0")

    def serve_house_arrest(self, sock: socket.socket) -> None:
        request = _recv_plist(sock)
        assert request["Command"] == "VendDocuments"
        if request["Identifier"] not in self.apps:
            _send_plist(sock, {"Error": "ApplicationLookupFailed"})
            return
        container = self.containers / request["Identifier"]
        (container / "Documents").mkdir(parents=True, exist_ok=True)
        _send_plist(sock, {"Status": "Complete"})
        self.serve_folder(sock, container)

    # diagnostics, log and home screen

    def serve_diagnostics(self, sock: socket.socket) -> None:
        battery = {
            "CurrentCapacity": self.battery_level,
            "IsCharging": True,
            "CycleCount": 312,
            "DesignCapacity": 3200,
            "FullChargeCapacity": 2880,
            "Temperature": 2950,
            "AdapterDetails": {"Watts": 15, "Description": "pd charger"},
        }
        while True:
            request = _recv_plist(sock)
            match request["Request"]:
                case "IORegistry":
                    entry = request.get("EntryClass") or request["EntryName"]
                    known = {"IOPMPowerSource": battery | self.registry.get("IOPMPowerSource", {})}
                    answer = (self.registry | known).get(entry, {})
                    _send_plist(sock, {"Status": "Success", "Diagnostics": {"IORegistry": answer}})
                case "Restart" | "Shutdown" | "Sleep" as action:
                    self.power_requests.append(action)
                    _send_plist(sock, {"Status": "Success"})
                case "Goodbye":
                    return
                case other:
                    raise AssertionError(f"unexpected diagnostics request {other}")

    def serve_log(self, sock: socket.socket) -> None:
        for line in self.log_lines:
            sock.sendall(line.encode() + b"\n\0")
        _recv_exactly(sock, 1)  # the client ends the log

    def serve_springboard(self, sock: socket.socket) -> None:
        while True:
            request = _recv_plist(sock)
            match request["command"]:
                case "getIconState":
                    _send_plist(sock, self.home_screen)
                case "setIconState":
                    self.home_screen = request["iconState"]
                    _send_plist(sock, {})
                case "getIconPNGData":
                    icon = self.icons.get(request["bundleId"])
                    _send_plist(sock, {} if icon is None else {"pngData": icon})
                case "getWallpaperPreviewImage":
                    assert request["wallpaperName"] == "lockscreen"
                    _send_plist(sock, {} if self.lock_screen is None else {"pngData": self.lock_screen})
                case _:  # a backup asks for other things, and accepts no answer
                    pass

    def serve_provisioning(self, sock: socket.socket) -> None:
        while True:
            request = _recv_plist(sock)
            match request["MessageType"]:
                case "CopyAll":
                    _send_plist(sock, {"Status": 0, "Payload": list(self.provisioning.values())})
                case "Install":
                    content = request["Profile"]
                    self.provisioning[plistlib.loads(content[content.index(b"<?xml") : -4])["UUID"]] = content
                    _send_plist(sock, {"Status": 0})
                case "Remove":
                    del self.provisioning[request["ProfileID"]]
                    _send_plist(sock, {"Status": 0})
                case other:
                    raise AssertionError(f"unexpected provisioning message {other}")

    # developer services

    def serve_image_mounter(self, sock: socket.socket) -> None:
        while True:
            request = _recv_plist(sock)
            match request["Command"]:
                case "LookupImage":
                    signature = {"ImageSignature": [b"signature"]} if self.image_mounted else {}
                    _send_plist(sock, {"Status": "Complete", **signature})
                case "CopyDevices":
                    _send_plist(sock, {"EntryList": []})
                case "Hangup":
                    return
                case other:
                    raise AssertionError(f"unexpected image mounter command {other}")

    def serve_developer_mode(self, sock: socket.socket) -> None:
        assert _recv_plist(sock) == {"action": 0}
        self.developer_mode_revealed = True
        _send_plist(sock, {"success": True})

    def serve_screen(self, sock: socket.socket) -> None:
        _send_plist(sock, ["DLMessageVersionExchange", 400, 0])
        _recv_plist(sock)
        _send_plist(sock, ["DLMessageDeviceReady"])
        while True:
            assert _recv_plist(sock)[1] == {"MessageType": "ScreenShotRequest"}
            answer = {"MessageType": "ScreenShotReply", "ScreenShotData": self.screen}
            _send_plist(sock, ["DLMessageProcessMessage", answer])

    # contacts

    def serve_contacts(self, sock: socket.socket) -> None:
        _send_plist(sock, ["DLMessageVersionExchange", 400, 0])
        _recv_plist(sock)
        _send_plist(sock, ["DLMessageDeviceReady"])
        name = "com.apple.Contacts"
        while (message := _recv_plist(sock))[0] != "DLMessageDisconnect":
            assert message[1] == name
            match message[0]:
                case "SDMessageSyncDataClassWithDevice" if self.contacts_refusal:
                    _send_plist(sock, ["SDMessageRefuseToSyncDataClassWithComputer", name, self.contacts_refusal])
                case "SDMessageSyncDataClassWithDevice":
                    _send_plist(sock, ["SDMessageSyncDataClassWithComputer", name, "SDSyncTypeSlow", 106])
                case "SDMessageGetAllRecordsFromDevice":
                    _send_plist(sock, ["SDMessageProcessChanges", name, self.contacts, False])
                case "SDMessageGetChangesFromDevice":
                    _send_plist(sock, ["SDMessageProcessChanges", name, "___EmptyParameterString___", False])
                case "SDMessageAcknowledgeChangesFromDevice":
                    _send_plist(sock, ["SDMessageDeviceReadyToReceiveChanges", name])
                case "SDMessageProcessChanges":
                    identifiers = {key: str(len(self.contacts) + index) for index, key in enumerate(message[2])}
                    for key, record in message[2].items():
                        owners = [identifiers[owner] for owner in record.get("contact", [])]
                        self.contacts[identifiers[key]] = record | ({"contact": owners} if owners else {})
                    _send_plist(sock, ["SDMessageRemapRecordIdentifiers", name, identifiers])
                case "SDMessageFinishSessionOnDevice":
                    _send_plist(sock, ["SDMessageDeviceFinishedSession", name])
                case other:
                    raise AssertionError(f"unexpected sync message {other}")

    # apps

    def serve_installation_proxy(self, sock: socket.socket) -> None:
        while True:
            request = _recv_plist(sock)
            options = request.get("ClientOptions", {})
            wanted = options.get("ApplicationType", "Any")
            apps = {k: v for k, v in self.apps.items() if wanted in ("Any", v["ApplicationType"])}
            match request["Command"]:
                case "Lookup":
                    _send_plist(sock, {"LookupResult": apps, "Status": "Complete"})
                case "Browse":
                    _send_plist(sock, {"CurrentList": list(apps.values())})
                    _send_plist(sock, {"Status": "Complete"})
                case "Install":
                    assert (self.media / request["PackagePath"].lstrip("/")).is_file()
                    self.apps["com.example.installed"] = {
                        "CFBundleIdentifier": "com.example.installed",
                        "ApplicationType": "User",
                    }
                    _send_plist(sock, {"Status": "Complete"})
                case "Uninstall":
                    del self.apps[request["ApplicationIdentifier"]]
                    _send_plist(sock, {"Status": "Complete"})
                case other:
                    raise AssertionError(f"unexpected installation_proxy command {other}")

    # backups

    def serve_backup(self, sock: socket.socket) -> None:
        _send_plist(sock, ["DLMessageVersionExchange", 400, 0])
        _recv_plist(sock)
        _send_plist(sock, ["DLMessageDeviceReady"])
        hello = _recv_plist(sock)[1]
        version = hello["SupportedProtocolVersions"][-1]
        _send_plist(sock, ["DLMessageProcessMessage", {"ErrorCode": 0, "ProtocolVersion": version}])
        while (message := _recv_plist(sock))[0] != "DLMessageDisconnect":
            request = message[1]
            match request["MessageName"]:
                case "Backup" if self.locked:  # the answer of a real iPhone if nobody enters the passcode
                    refusal = {"ErrorCode": 208, "ErrorDescription": "Device locked (MBErrorDomain/208)"}
                    _send_plist(sock, ["DLMessageProcessMessage", {"MessageName": "Response", **refusal}])
                    continue
                case "Backup":
                    reply = self.send_backup_files(sock)
                    if self.hold_backup:  # never report the end, like a long backup
                        while reply[0] != "DLMessageDisconnect":
                            reply = _recv_plist(sock)
                        self.backup_disconnected = True
                        return
                case "Restore":
                    self.restore_options = request["Options"]
                    self.restored_manifest = self.fetch(sock, f"{request['SourceIdentifier']}/Manifest.plist")
                    self.restored_database = self.fetch(sock, f"{request['SourceIdentifier']}/Manifest.db")
                case "ChangePassword":
                    self.backup_passwords.append((request.get("OldPassword", ""), request.get("NewPassword", "")))
                    self.will_encrypt = "NewPassword" in request
                case other:
                    raise AssertionError(f"unexpected backup request {other}")
            _send_plist(sock, ["DLMessageProcessMessage", {"ErrorCode": 0}])

    def send_backup_files(self, sock: socket.socket) -> Any:
        files = [path for path in sorted(self.backup_source.rglob("*")) if path.is_file()]
        for folder in sorted({path.parent for path in files}):
            name = f"{self.udid}/{folder.relative_to(self.backup_source)}"
            _send_plist(sock, ["DLMessageCreateDirectory", name, "___EmptyParameterString___"])
            _recv_plist(sock)
        _send_plist(sock, ["DLMessageUploadFiles", [], 42.4, 0])
        for path in files:
            _send_text(sock, f"/device/{path.name}")
            _send_text(sock, f"{self.udid}/{path.relative_to(self.backup_source)}")
            data = path.read_bytes()
            sock.sendall(struct.pack(">IB", len(data) + 1, 0x0C) + data)
            sock.sendall(struct.pack(">IB", 1, 0))
        sock.sendall(struct.pack(">I", 0))
        return _recv_plist(sock)

    def fetch(self, sock: socket.socket, name: str) -> bytes:
        content = b""
        _send_plist(sock, ["DLMessageDownloadFiles", [name], 0, 50.0])
        (size,) = struct.unpack(">I", _recv_exactly(sock, 4))
        _recv_exactly(sock, size)
        while True:
            size, code = struct.unpack(">IB", _recv_exactly(sock, 5))
            if code != 0x0C:
                break
            content += _recv_exactly(sock, size - 1)
        _recv_exactly(sock, 4)
        _recv_plist(sock)
        return content


class SimulatedUsbmuxd:
    """The socket the CLI connects to, with any number of simulated devices behind it."""

    def __init__(self, socket_path: Path) -> None:
        self.devices: list[SimulatedIPhone] = []
        self.pair_records: dict[str, bytes] = {}
        self.errors: list[BaseException] = []
        self.requests: list[str] = []
        self.sockets: set[socket.socket] = set()
        serve = self.serve
        errors = self.errors
        sockets = self.sockets

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                sockets.add(self.request)
                try:
                    with contextlib.suppress(EOFError, ConnectionError):
                        serve(self.request)
                except BaseException as error:  # reported by the fixture, so no failure is lost
                    errors.append(error)
                finally:
                    sockets.discard(self.request)

        self.server: socketserver.BaseServer
        if sys.platform == "win32" or USE_PORT:
            server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
            self.address = f"127.0.0.1:{server.server_address[1]}"
        else:
            server = socketserver.ThreadingUnixStreamServer(str(socket_path), Handler)
            self.address = str(socket_path)
        server.daemon_threads = True
        self.server = server
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def drop_connections(self) -> None:
        """What happens to the running programs when the user removes the cable."""
        for sock in list(self.sockets):
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def serve(self, sock: socket.socket) -> None:
        while True:
            length, _, _, tag = MUX_HEADER.unpack(_recv_exactly(sock, MUX_HEADER.size))
            request = plistlib.loads(_recv_exactly(sock, length - MUX_HEADER.size))
            self.requests.append(request["MessageType"])
            answer: Plist = {"MessageType": "Result", "Number": 0}
            service: Callable[[socket.socket], None] | None = None
            match request["MessageType"]:
                case "ListDevices":
                    answer = {"DeviceList": [self.attached(i) for i in range(len(self.devices))]}
                case "ReadBUID":
                    answer = {"BUID": "buid"}
                case "ReadPairRecord":
                    answer = self.read_pair_record(request["PairRecordID"])
                case "SavePairRecord":
                    self.pair_records[request["PairRecordID"]] = request["PairRecordData"]
                case "Connect":
                    number = int(request["DeviceID"])
                    if number > len(self.devices):  # removed since the program asked for the list
                        answer["Number"] = 2
                    else:
                        service = self.devices[number - 1].connect(socket.ntohs(request["PortNumber"]))
                case other:
                    raise AssertionError(f"unexpected usbmuxd request {other}")
            body = plistlib.dumps(answer)
            sock.sendall(MUX_HEADER.pack(MUX_HEADER.size + len(body), 1, MUX_PLIST, tag) + body)
            if service is not None:
                service(sock)
                return

    def attached(self, index: int) -> Plist:
        properties = {"SerialNumber": self.devices[index].udid, "ConnectionType": "USB"}
        return {"MessageType": "Attached", "DeviceID": index + 1, "Properties": properties}

    def read_pair_record(self, udid: str) -> Plist:
        if udid in self.pair_records:
            return {"PairRecordData": self.pair_records[udid]}
        if any(device.udid == udid and device.trusted for device in self.devices):
            return {"PairRecordData": plistlib.dumps({"HostID": "host", "SystemBUID": "buid", "EscrowBag": b"escrow"})}
        return {"MessageType": "Result", "Number": 2}


class SimulatedNetwork:
    """The TCP ports of one device on a loopback address, as a device on the same Wi-Fi network has them."""

    def __init__(self, device: SimulatedIPhone, address: str) -> None:
        self.address = address
        self.errors: list[BaseException] = []
        errors = self.errors

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                try:
                    with contextlib.suppress(EOFError, ConnectionError):
                        device.connect(self.request.getsockname()[1])(self.request)
                except BaseException as error:  # reported by the fixture, so no failure is lost
                    errors.append(error)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        ports = [LOCKDOWN_PORT, *device.ports.values()]
        self.servers = [Server((address, port), Handler) for port in ports]
        self.threads = [
            threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True) for server in self.servers
        ]
        for thread in self.threads:
            thread.start()

    def close(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()
        for thread in self.threads:
            thread.join()

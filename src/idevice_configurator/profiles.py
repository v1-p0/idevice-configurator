# ABOUTME: Builds configuration profiles (.mobileconfig): restrictions, single-app (kiosk) mode and Wi-Fi networks.
# ABOUTME: Each kind has a fixed identifier, so installing it again replaces the earlier version.
import re
from collections.abc import Iterable
from typing import Any
from uuid import uuid4

from idevice_configurator import payloads
from idevice_configurator.editor import IDENTIFIER_PREFIX, to_plist
from idevice_configurator.errors import SupervisorError

# Apple's com.apple.applicationaccess keys. iOS ignores a key it does not know, so a typing error
# would silently leave the device unrestricted. That is why other keys are rejected.
_SWITCHES = [field.key for field in payloads.kinds()["restrictions"].fields if field.type == "switch"]
DENY_KEYS = frozenset(key for key in _SWITCHES if key.startswith("allow"))
FORCE_KEYS = frozenset(key for key in _SWITCHES if key.startswith("force"))

# Apple's keys use names that differ from the names on the device, and words that lose their capitals.
LABEL_WORDS = {
    "ui app installation": "app installation from the App Store",
    "ui configuration": "manual configuration",
    "video conferencing": "FaceTime",
    "fingerprint": "Touch ID and Face ID",
    "screen shot": "screenshots",
    "air drop": "AirDrop",
    "air print": "AirPrint",
    "app clips": "App Clips",
    "assistant": "Siri",
    "auto fill": "AutoFill",
    "bluetooth": "Bluetooth",
    "chat": "iMessage",
    "cloud": "iCloud",
    "esim": "eSIM",
    "find my": "Find My",
    "game center": "Game Center",
    "i tunes": "iTunes",
    "in app": "in-app",
    "music service": "Apple Music",
    "news": "News",
    "passbook": "Wallet",
    "safari": "Safari",
    "tls": "TLS",
    "usb": "USB",
    "vpn": "VPN",
    "watch": "Apple Watch",
    "wi fi": "Wi-Fi",
}


def restriction_label(key: str) -> str:
    """A readable name, for example "Forbid camera" for allowCamera."""
    verb = "Forbid" if key.startswith("allow") else "Force"
    words = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", key.removeprefix("allow").removeprefix("force"))
    label = " ".join(words).lower()
    for word, name in LABEL_WORDS.items():
        label = re.sub(rf"\b{word}\b", name, label)
    return f"{verb} {label}"


def _build(kind: str, display_name: str, payload_type: str, settings: dict[str, Any]) -> bytes:
    identifier = f"{IDENTIFIER_PREFIX}.{kind}"
    payload = {
        "PayloadType": payload_type,
        "PayloadIdentifier": f"{identifier}.payload",
        "PayloadUUID": str(uuid4()).upper(),
        "PayloadVersion": 1,
        "PayloadDisplayName": display_name,
        **settings,
    }
    return to_plist(
        {
            "PayloadType": "Configuration",
            "PayloadIdentifier": identifier,
            "PayloadUUID": str(uuid4()).upper(),
            "PayloadVersion": 1,
            "PayloadDisplayName": display_name,
            "PayloadContent": [payload],
        }
    )


def restrictions(deny: Iterable[str], force: Iterable[str]) -> bytes:
    deny, force = list(deny), list(force)
    if unknown := [*(set(deny) - DENY_KEYS), *(set(force) - FORCE_KEYS)]:
        raise SupervisorError(
            f"Unknown restriction: {', '.join(sorted(unknown))}. 'profile restriction-keys' lists the valid ones."
        )
    if not deny and not force:
        raise SupervisorError("Give at least one restriction with --deny or --force.")
    settings = {key: False for key in deny} | {key: True for key in force}
    return _build("restrictions", "Restrictions", "com.apple.applicationaccess", settings)


def wifi(ssid: str, password: str, *, hidden: bool) -> bytes:
    """An empty password means an open network."""
    settings = {"SSID_STR": ssid, "HIDDEN_NETWORK": hidden, "AutoJoin": True, "EncryptionType": "None"}
    if password:
        settings |= {"EncryptionType": "WPA", "Password": password}
    return _build(f"wifi.{ssid}", f"Wi-Fi: {ssid}", "com.apple.wifi.managed", settings)


def kiosk(bundle_identifier: str) -> bytes:
    return _build("kiosk", "Single App Mode", "com.apple.app.lock", {"App": {"Identifier": bundle_identifier}})

# ABOUTME: The kinds of settings that a profile can have on iOS, with all their fields.
# ABOUTME: `make schema` makes the data from Apple's schema. This file adds what that schema does not say.
import dataclasses
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

SCHEMA = Path(__file__).with_name("payload_schema.json")

FieldType = Literal[
    # One value.
    "text",
    "password",
    "url",
    "reference",  # the PayloadUUID of a certificate in the same profile
    "number",
    "real",
    "switch",
    "date",
    # The content of a file.
    "file",
    "certificate",
    "picture",
    # More than one value.
    "group",
    "list",
    "map",
    "plist",  # values that Apple does not describe
]
FILES = ("file", "certificate", "picture")


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: FieldType
    text: str = ""
    required: bool = False
    choices: tuple[Any, ...] = ()
    minimum: int | None = None
    maximum: int | None = None
    pattern: str = ""
    # What the device does without the key.
    default: Any = None
    introduced: str = ""
    deprecated: str = ""
    removed: str = ""
    supervised: bool = False
    mdm_only: bool = False
    fields: tuple[Field, ...] = ()
    item: Field | None = None

    @property
    def has_parts(self) -> bool:
        """A group, or a list of groups or of other lists. The other lists contain only simple values."""
        return self.type == "group" or (self.item is not None and self.item.type in ("group", "list"))


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    payload_type: str
    fields: tuple[Field, ...]
    # The keys that each payload has, for example its name.
    common: tuple[Field, ...] = ()
    text: str = ""
    # Apple allows some kinds only one time in a profile.
    multiple: bool = False
    # A device refuses the profile unless it comes from a management server.
    mdm_only: bool = False
    # Apple does not describe the keys.
    free: bool = False
    introduced: str = ""
    deprecated: str = ""
    removed: str = ""
    supervised: bool = False

    @property
    def every(self) -> tuple[Field, ...]:
        return (*self.fields, *self.common)


# Devices with an older version are rare, so `notes` does not name an older one.
OLD_IOS = 14

# Better first values than none, or than the first one in Apple's list.
PRESETS: dict[str, dict[str, Any]] = {
    "mail": {
        "IncomingMailServerAuthentication": "EmailAuthPassword",
        "IncomingMailServerUseSSL": True,
        "OutgoingMailServerAuthentication": "EmailAuthPassword",
        "OutgoingMailServerUseSSL": True,
    },
    "passcode": {"forcePIN": True},
    "global-http-proxy": {"ProxyType": "Manual"},
}
# For NEEDED_WITH: the other field has a value, and it is not important which one.
SET = object()
_PROXY = (
    ("ProxyServer", "ProxyType", "Manual"),
    ("ProxyServerPort", "ProxyType", "Manual"),
)
# Fields that Apple requires only while another field has a certain value. Its schema says this only in a text.
NEEDED_WITH: dict[str, tuple[tuple[str, str, Any], ...]] = {
    "dns-settings": (
        ("DNSSettings.ServerURL", "DNSSettings.DNSProtocol", "HTTPS"),
        ("DNSSettings.ServerName", "DNSSettings.DNSProtocol", "TLS"),
    ),
    "global-http-proxy": _PROXY,
    "wi-fi": _PROXY,
    "802-1x-global-ethernet": _PROXY,
    "extensible-single-sign-on": (
        ("URLs", "Type", "Redirect"),
        ("Hosts", "Type", "Credential"),
    ),
    "vpn": (
        ("VPNSubType", "VPNType", "VPN"),
        ("VPN", "VPNType", "VPN"),
        ("IPSec", "VPNType", "IPSec"),
        ("IKEv2", "VPNType", "IKEv2"),
        ("PPP", "VPNType", "L2TP"),
        ("AlwaysOn", "VPNType", "AlwaysOn"),
        ("DNS.ServerURL", "DNS.DNSProtocol", "HTTPS"),
        ("DNS.ServerName", "DNS.DNSProtocol", "TLS"),
        ("Proxies.HTTPPort", "Proxies.HTTPProxy", SET),
        ("Proxies.HTTPSPort", "Proxies.HTTPSProxy", SET),
    ),
    "web-content-filter": (
        ("UserDefinedName", "FilterType", "Plugin"),
        ("PluginBundleID", "FilterType", "Plugin"),
        ("FilterDataProviderBundleIdentifier", "FilterSockets", True),
        ("URLFilterParameters", "FilterURLs", True),
    ),
}


def _field(data: dict[str, Any]) -> Field:
    parts: dict[str, Any] = {
        "choices": tuple(data.get("choices", ())),
        "fields": tuple(_field(item) for item in data.get("fields", ())),
        "item": _field(data["item"]) if "item" in data else None,
    }
    return Field(**(data | parts))


def _kind(data: dict[str, Any]) -> Kind:
    parts: dict[str, Any] = {"fields": tuple(_field(item) for item in data["fields"])}
    return Kind(**(data | parts))


@lru_cache(maxsize=1)
def _schema() -> tuple[Kind, dict[str, Kind]]:
    data = json.loads(SCHEMA.read_text(encoding="utf-8"))
    common = tuple(_field(item) for item in data["common"])
    found = (dataclasses.replace(_kind(item), common=common) for item in data["kinds"])
    return _kind(data["general"]), {kind.name: kind for kind in found}


def general() -> Kind:
    """The settings of the profile itself."""
    return _schema()[0]


def kinds() -> dict[str, Kind]:
    return _schema()[1]


def kind_of(settings: dict[str, Any]) -> Kind | None:
    """The kind of these settings. Two kinds can have one payload type, and then a key with one choice decides."""
    found = [kind for kind in kinds().values() if kind.payload_type == settings.get("PayloadType")]
    fixed = [(kind, [field for field in kind.fields if len(field.choices) == 1]) for kind in found]
    fixed.sort(key=lambda pair: -len(pair[1]))
    return next((kind for kind, only in fixed if all(settings.get(f.key) == f.choices[0] for f in only)), None) or (
        found[0] if found else None
    )


def notes(item: Field | Kind) -> str:
    """The limits of a field or a kind, for example "Supervised devices. iOS 17.0 or later."."""
    parts = [
        "Only from a management server (MDM)." if item.mdm_only else "",
        "Supervised devices." if item.supervised else "",
        f"iOS {item.introduced} or later." if item.introduced and int(item.introduced.split(".")[0]) >= OLD_IOS else "",
        f"Removed in iOS {item.removed}." if item.removed else "",
        f"Deprecated since iOS {item.deprecated}." if item.deprecated and not item.removed else "",
    ]
    return " ".join(part for part in parts if part)

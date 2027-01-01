# ABOUTME: Creates and edits configuration profiles (.mobileconfig) with the kinds of settings in payloads.py.
# ABOUTME: It keeps the settings and keys that it does not know, so it can edit profiles from other programs.
import base64
import binascii
import datetime
import json
import plistlib
import re
from collections.abc import Iterator, Sequence
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

from idevice_configurator import envelope, local_time, payloads, private_files
from idevice_configurator.errors import DAMAGED_CERTIFICATE, DAMAGED_PLIST, SupervisorError
from idevice_configurator.payloads import FILES, Field, Kind

IDENTIFIER_PREFIX = "idevice-configurator"
NOT_A_PROFILE = "The file is not a configuration profile."
SWITCH = {"true": True, "false": False}
# The editor writes these keys itself.
AUTOMATIC = ("PayloadType", "PayloadIdentifier", "PayloadUUID", "PayloadVersion")
CERTIFICATE_TYPES = tuple(f"com.apple.security.{name}" for name in ("root", "pkcs1", "pkcs12", "pem", "scep", "acme"))
SECRET = re.compile(r"password|secret|challenge|token|passphrase", re.IGNORECASE)
NO_SETTINGS = "This has no settings of a profile."
VERSION = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3}){0,2}")
PLIST_START, PLIST_END = '<plist version="1.0">', "</plist>"


@dataclass(frozen=True)
class Part:
    """The profile itself (number 0), or one group of settings in it."""

    number: int
    kind: str  # empty for settings that the editor does not know
    title: str
    detail: str


def _unique() -> str:
    return uuid4().hex[:12]


# Values as text


def to_plist(value: Any) -> bytes:
    try:
        return plistlib.dumps(value, sort_keys=False)
    except DAMAGED_PLIST as error:
        raise SupervisorError("a profile cannot contain this character or value.") from error


def _parse_plist(text: str | bytes) -> Any:
    data = text.encode() if isinstance(text, str) else text
    if not data.lstrip().startswith((b"<?xml", b"<plist", b"bplist")):
        data = PLIST_START.encode() + data + PLIST_END.encode()
    try:
        content = plistlib.loads(data)
    except DAMAGED_PLIST as error:
        raise SupervisorError(f"This is not a property list: {error}") from error
    to_plist(content)  # The binary form can have values that the form of profiles does not have.
    return content


def _plist_text(value: Any) -> str:
    text = to_plist(value).decode()
    return text[text.index(PLIST_START) + len(PLIST_START) : text.rindex(PLIST_END)].strip()


def _parse_map(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in filter(str.strip, text.splitlines()):
        key, equals, value = line.partition("=")
        if not equals or not key.strip():
            raise SupervisorError("write one KEY=VALUE on each line.")
        found[key.strip()] = value.strip()
    return found


def _certificate(content: bytes) -> bytes:
    try:
        read = x509.load_pem_x509_certificate if b"-----BEGIN" in content else x509.load_der_x509_certificate
        return read(content).public_bytes(Encoding.DER)
    except DAMAGED_CERTIFICATE as error:
        raise SupervisorError("the file is not a certificate in PEM or DER form.") from error


def _number(field: Field, text: str) -> int | float:
    pattern = r"-?[0-9]{1,18}" if field.type == "number" else r"-?[0-9]{1,18}(\.[0-9]{1,9})?"
    value = (int if field.type == "number" else float)(text) if re.fullmatch(pattern, text) else None
    low, high = field.minimum, field.maximum
    if value is None or (low is not None and value < low) or (high is not None and value > high):
        raise SupervisorError(f"write {describe_values(field)}.")
    return value


def _parse_simple(field: Field, text: str) -> Any:
    match field.type:
        case "switch":
            if text not in SWITCH:
                raise SupervisorError("write true or false.")
            return SWITCH[text]
        case "number" | "real":
            value = _number(field, text)
        case "date":
            try:
                # A property list has only UTC. Without a time zone the date is the one of this computer.
                return local_time.convert(datetime.datetime.fromisoformat(text), datetime.UTC).replace(tzinfo=None)
            except (ValueError, OverflowError) as error:
                raise SupervisorError("write a date, for example 2027-01-31 or 2027-01-31T12:00.") from error
        case "map":
            return _parse_map(text)
        case "plist":
            return _parse_plist(text)
        case "file" | "certificate" | "picture":
            try:
                return base64.b64decode(text, validate=True)
            except binascii.Error as error:
                raise SupervisorError("write the bytes in Base64.") from error
        case "url":
            if not re.match(r"[A-Za-z][A-Za-z0-9+.-]*:.", text):
                raise SupervisorError("write a whole address, for example https://example.com.")
            value = text
        case _:
            value = text
    if field.choices and value not in field.choices:
        raise SupervisorError(f"use one of {describe_values(field)}.")
    if field.pattern and not re.search(field.pattern, str(value)):
        raise SupervisorError(f"the text must have the form {field.pattern}")
    return value


def _parse(field: Field, value: str | bytes) -> Any:
    """The value for the property list, or None for nothing."""
    if not value:
        return None
    if field.has_parts:
        raise SupervisorError("this has fields of its own. Set those.")
    if isinstance(value, str):
        if field.item is not None:
            item = field.item
            return [_parse_simple(item, line.strip()) for line in value.splitlines() if line.strip()] or None
        return _parse_simple(field, value)
    match field.type:
        case "certificate":
            return _certificate(value)
        case "picture" if not value.startswith(b"\x89PNG"):
            raise SupervisorError("the picture must be a PNG file.")
        case "picture" | "file":
            return value
        case "plist":
            return _parse_plist(value)
        case _:
            raise SupervisorError("this field does not take a file.")


def text_of(field: Field, value: Any) -> str:
    """The value in the form that `Profile.set` accepts. A file has only its size."""
    match value:
        case None:
            return ""
        case _ if field.type == "plist":
            return _plist_text(value)
        case bool():
            return str(value).lower()
        case bytes():
            return f"{len(value)} bytes"
        case datetime.datetime():
            with suppress(ValueError, OverflowError):  # the first and the last day have no local time everywhere
                value = local_time.convert(value.replace(tzinfo=datetime.UTC)).replace(tzinfo=None)
            return value.isoformat(timespec="minutes")
        case dict():
            return "\n".join(f"{key}={item}" for key, item in cast(dict[str, Any], value).items())
        case list():
            items = cast(list[Any], value)
            return "\n".join(
                base64.b64encode(item).decode() if isinstance(item, bytes) else str(item) for item in items
            )
        case _:
            return str(value)


def describe_values(field: Field) -> str:
    if field.choices:
        return ", ".join(str(choice) for choice in field.choices)
    match field.type:
        case "number" | "real":
            low, high = field.minimum, field.maximum
            if low is not None and high is not None:
                return f"a number, {low} to {high}"
            limit = f", {low} or more" if low is not None else f", {high} or less" if high is not None else ""
            return f"a number{limit}"
        case "switch":
            return "true, false"
        case "list" if field.item is not None:
            return f"list of {describe_values(field.item)}"
        case "map":
            return "lines of KEY=VALUE"
        case "plist":
            return "a property list"
        case "reference":
            return "the UUID of a certificate"
        case kind if kind in FILES:
            return "a file"
        case _:
            return field.type


# Values in the tree of a property list


def _read(value: Any, keys: list[str]) -> Any:
    for key in keys:
        if isinstance(value, dict):
            value = cast(dict[str, Any], value).get(key)
        elif isinstance(value, list) and key.isdecimal() and int(key) < len(cast(list[Any], value)):
            value = cast(list[Any], value)[int(key)]
        else:
            return None
    return value


def _write(container: Any, fields: tuple[Field, ...], keys: list[str], value: Any) -> None:
    """Set a value, or remove it with None. Groups and lists that become empty go too, but not the items of a list."""
    key, below = keys[0], keys[1:]
    # A list has the same field for each item.
    field = fields[0] if isinstance(container, list) else next(item for item in fields if item.key == key)
    if below:
        kind = dict if field.type == "group" else list
        current = _read(container, [key])
        inner = cast(Any, current if isinstance(current, kind) else kind())
        _write(inner, field.fields if field.type == "group" else _item(field), below, value)
        value = inner if inner or isinstance(container, list) else None
    if isinstance(container, dict):
        if value is None:
            cast(dict[str, Any], container).pop(key, None)
        else:
            container[key] = value
        return
    items, index = cast(list[Any], container), int(key)
    if index > len(items):
        raise SupervisorError(f"The list has only {len(items)} entries, so there is no number {index}.")
    if value is None:
        del items[index : index + 1]
    else:
        items[index : index + 1] = [value]


def _item(field: Field) -> tuple[Field, ...]:
    return (field.item,) if field.item is not None else ()


def first_value(field: Field, *, wanted: bool = False) -> Any:
    """What the editor writes for a required field, or None if only the user can know it.

    A group that is not required stays empty, because its own required fields apply only if the user wants the group.
    """
    if field.type == "group" and (field.required or wanted):
        return {item.key: value for item in field.fields if (value := first_value(item)) is not None} or None
    if not field.required:
        return None
    if field.choices:
        return field.default if field.default is not None else field.choices[0]
    return bool(field.default) if field.type == "switch" else None


class Profile:
    def __init__(self, content: dict[str, Any]) -> None:
        self._content = content

    @classmethod
    def create(cls, name: str) -> Profile:
        if not name.strip():
            raise SupervisorError("The name of the profile is empty.")
        to_plist(name)
        return cls(
            {
                "PayloadType": payloads.general().payload_type,
                "PayloadIdentifier": f"{IDENTIFIER_PREFIX}.{_unique()}",
                "PayloadVersion": 1,
                "PayloadDisplayName": name.strip(),
                "PayloadContent": [],
            }
        )

    @classmethod
    def load(cls, data: bytes, *, signed: bool = False) -> Profile:
        """Open a profile. Only a caller that expects the loss of the signature can open a signed one."""
        if envelope.is_signed(data):
            if not signed:
                raise SupervisorError("The profile is signed. A change breaks the signature, so it cannot be edited.")
            data = envelope.content(data)
        try:
            content = _parse_plist(data)
        except SupervisorError as error:
            raise SupervisorError(NOT_A_PROFILE) from error
        if not isinstance(content, dict):
            raise SupervisorError(NOT_A_PROFILE)
        return cls.from_content(cast(dict[str, Any], content))

    @classmethod
    def from_content(cls, content: dict[str, Any]) -> Profile:
        if "EncryptedPayloadContent" in content:
            raise SupervisorError("The profile is encrypted for one device, so it cannot be edited.")
        parts = content.get("PayloadContent")
        if content.get("PayloadType") != payloads.general().payload_type or not isinstance(parts, list):
            raise SupervisorError(NOT_A_PROFILE)
        if not all(isinstance(part, dict) for part in cast(list[Any], parts)):
            raise SupervisorError(NOT_A_PROFILE)
        return cls(content)

    def dump(self) -> bytes:
        """The identifier stays, so the device replaces the installed version. The UUID says that it changed."""
        return to_plist(self._content | {"PayloadUUID": str(uuid4()).upper()})

    @property
    def groups(self) -> list[dict[str, Any]]:
        return self._content["PayloadContent"]

    def settings(self, number: int) -> dict[str, Any]:
        """The raw settings: of the profile itself with number 0, or of one of its parts."""
        if number == 0:
            return self._content
        if not 0 < number <= len(self.groups):
            raise SupervisorError(f"The profile has no settings with number {number}.")
        return self.groups[number - 1]

    def kind(self, number: int) -> Kind | None:
        return payloads.general() if number == 0 else payloads.kind_of(self.settings(number))

    def parts(self) -> list[Part]:
        return [self._part(number) for number in range(len(self.groups) + 1)]

    def _part(self, number: int) -> Part:
        kind, settings = self.kind(number), self.settings(number)
        if number == 0:
            return Part(0, "general", str(settings.get("PayloadDisplayName", "")), "")
        if kind is None:
            return Part(number, "", str(settings.get("PayloadType", "")), "")
        texts = (
            settings.get(field.key) for field in kind.fields if field.type in ("text", "url") and not field.choices
        )
        detail = next((str(text) for text in texts if text), "") or _common_name(settings.get("PayloadContent"))
        return Part(number, kind.name, kind.label, detail)

    def certificates(self) -> dict[str, str]:
        """The names of the certificates in the profile, by the UUID with which other settings refer to them."""
        return {
            str(self.settings(part.number).get("PayloadUUID")): f"{part.title} {part.detail}".strip()
            for part in self.parts()
            if self.settings(part.number).get("PayloadType") in CERTIFICATE_TYPES
        }

    def field(self, number: int, path: str) -> Field:
        """The field at a path. A path has the keys with dots between them, and numbers for the entries of a list."""
        kind = self.kind(number)
        if kind is None:
            raise SupervisorError("The tool does not know the fields of these settings.")
        fields, found = kind.every, None
        for key in path.split("."):
            if found is not None and found.item is not None:
                found = found.item if key.isdecimal() else None
            else:
                found = next((field for field in fields if field.key == key), None)
            if found is None:
                raise SupervisorError(f"{kind.label} has no field {path}.")
            fields = found.fields
        assert found is not None  # noqa: S101 - split always gives one key or more
        return found

    def value(self, number: int, path: str) -> Any:
        """The value in the profile, or None. The default of the device is not in the profile."""
        return _read(self.settings(number), path.split("."))

    def add(self, name: str) -> int:
        """Add settings of one kind, or of any payload type with a dot in its name. Returns their number."""
        kind = payloads.kinds().get(name)
        if kind is None and not re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", name):
            raise SupervisorError(f"Unknown kind of settings: {name}. 'profile kinds' lists them.")
        payload_type, label = (kind.payload_type, kind.label) if kind else (name, name)
        self._check_single(kind, self.groups)
        payload: dict[str, Any] = {
            "PayloadType": payload_type,
            "PayloadIdentifier": self._identifier(name),
            "PayloadUUID": str(uuid4()).upper(),
            "PayloadVersion": 1,
            "PayloadDisplayName": label,
        }
        if kind:
            payload |= {field.key: value for field in kind.fields if (value := first_value(field)) is not None}
            payload |= payloads.PRESETS.get(name, {})
        self.groups.append(payload)
        return len(self.groups)

    def _identifier(self, name: str) -> str:
        return f"{self._content.get('PayloadIdentifier', IDENTIFIER_PREFIX)}.{name}.{_unique()}"

    @staticmethod
    def _check_single(kind: Kind | None, others: Sequence[dict[str, Any]]) -> None:
        if kind and not kind.multiple and any(item.get("PayloadType") == kind.payload_type for item in others):
            raise SupervisorError(f"A profile can have only one group of settings of this kind: {kind.label}.")

    def _renewed(self, settings: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """Copies with their own identifiers. References between them follow, for example to a certificate."""
        uuids = {str(old): str(uuid4()).upper() for item in settings if (old := item.get("PayloadUUID"))}
        return [
            _replace_texts(item, uuids)
            | {
                "PayloadIdentifier": self._identifier(str(item.get("PayloadType", "settings"))),
                "PayloadUUID": uuids.get(str(item.get("PayloadUUID"))) or str(uuid4()).upper(),
                "PayloadVersion": 1,
            }
            for item in settings
        ]

    def insert(self, settings: Sequence[dict[str, Any]]) -> list[int]:
        """Add copies of settings from `read_settings`. Returns their numbers."""
        payloads_after = [*self.groups]
        for item in self._renewed(settings):
            self._check_single(payloads.kind_of(item), payloads_after)
            payloads_after.append(item)
        first = len(self.groups) + 1
        self._content["PayloadContent"] = payloads_after
        return [*range(first, len(payloads_after) + 1)]

    def duplicate(self, number: int) -> int:
        return self.insert([self._payload(number)])[0]

    def renew(self) -> None:
        """Make this another profile, which a device installs next to the original."""
        self._content["PayloadIdentifier"] = f"{IDENTIFIER_PREFIX}.{_unique()}"
        self._content["PayloadContent"] = self._renewed(self.groups)

    def _payload(self, number: int) -> dict[str, Any]:
        if number == 0:
            raise SupervisorError("The settings with number 0 are the profile itself.")
        return self.settings(number)

    def export(self, number: int, suffix: str) -> bytes:
        """One group of settings as a property list or as JSON. This includes the passwords."""
        settings = self._payload(number)
        match suffix:
            case ".plist":
                return to_plist(settings)
            case ".json":
                try:
                    return (json.dumps(settings, ensure_ascii=False, indent=2) + "\n").encode()
                except TypeError as error:
                    message = "JSON cannot contain files or dates, and these settings have one. Use .plist."
                    raise SupervisorError(message) from error
            case _:
                raise SupervisorError("Use a file name that ends with .plist or .json.")

    def drop(self, number: int) -> None:
        if number == 0:
            raise SupervisorError("The general settings of a profile cannot be removed.")
        self.settings(number)
        del self.groups[number - 1]

    def set(self, number: int, path: str, value: str | bytes) -> None:
        """Set a field from text, or from the content of a file. An empty value removes it, or an entry of a list."""
        field = self.field(number, path)
        try:
            parsed = _parse(field, value)
            to_plist([] if parsed is None else parsed)
        except SupervisorError as error:
            raise SupervisorError(f"{field.label}: {error}") from error
        self._put(number, path, parsed)

    def _put(self, number: int, path: str, value: Any) -> None:
        kind = self.kind(number)
        _write(self.settings(number), kind.every if kind else (), path.split("."), value)

    def add_entry(self, number: int, path: str) -> str:
        """Add an entry to a list of groups or lists. Returns the path of the entry."""
        field = self.field(number, path)
        if field.item is None or not field.has_parts:
            raise SupervisorError(f"{field.label} is not a list of entries.")
        entries = self.value(number, path)
        entry = f"{path}.{len(cast(list[Any], entries)) if isinstance(entries, list) else 0}"
        self._put(number, entry, first_value(field.item, wanted=True) or ({} if field.item.type == "group" else []))
        return entry

    def raise_entry(self, number: int, path: str) -> None:
        """Move an entry of a list one place up. Some lists use the first entry that matches."""
        above, _, last = path.rpartition(".")
        entries, index = self.value(number, above), int(last)
        if isinstance(entries, list) and 0 < index < len(cast(list[Any], entries)):
            entries[index - 1 : index + 1] = [entries[index], entries[index - 1]]

    def raw(self, number: int) -> str:
        """All the settings of a part as a property list, without the keys that the editor writes itself."""
        return _plist_text({key: value for key, value in self.settings(number).items() if key not in AUTOMATIC})

    def set_raw(self, number: int, text: str | bytes) -> None:
        if number == 0:
            raise SupervisorError("The general settings cannot be edited as a property list.")
        content = _parse_plist(text)
        if not isinstance(content, dict):
            raise SupervisorError("The settings must be a dictionary: <dict>…</dict>.")
        settings = self.settings(number)
        kept = {key: settings[key] for key in AUTOMATIC if key in settings}
        self.groups[number - 1] = cast(dict[str, Any], content) | kept

    def visible(self, number: int) -> dict[str, Any]:
        """The settings to show or print: without secrets, and without the bytes of files."""
        automatic = {*AUTOMATIC, "PayloadContent"} if number == 0 else set(AUTOMATIC)
        return {key: _visible(key, value) for key, value in self.settings(number).items() if key not in automatic}

    def problems(self) -> list[str]:
        """What is missing before a device can accept the profile."""
        found = [] if self.groups else ["The profile has no settings."]
        certificates = self.certificates()
        for part in self.parts():
            settings, kind = self.settings(part.number), self.kind(part.number)
            label = kind.label if kind and part.number else "General" if kind else part.title
            if kind:
                missing = [*_missing(kind.every, settings), *self._missing_with_choice(part.number, kind)]
                # A group without values can be missing for two reasons.
                found += [f"{label}: {name} is missing." for name in dict.fromkeys(missing)]
                found += [
                    f"{label}: {field.label} refers to a certificate that is not in the profile."
                    for field, value in _used(kind.fields, settings)
                    if field.type == "reference" and str(value) not in certificates
                ]
            common = {field.key for field in kind.common} if kind else {"PayloadDisplayName"}
            if part.number and settings.keys() <= {*AUTOMATIC, *common}:
                found += [] if kind and _missing(kind.fields, settings) else [f"{label}: nothing is set."]
        return found

    def _missing_with_choice(self, number: int, kind: Kind) -> list[str]:
        return [
            self.field(number, path).label
            for path, choice, value in payloads.NEEDED_WITH.get(kind.name, ())
            if self.value(number, path) is None
            and ((now := self.value(number, choice)) == value or (value is payloads.SET and now is not None))
        ]

    def unsupported(self, oldest: str, newest: str) -> list[str]:
        """The settings that do not work on all the versions of iOS in a range. An empty text is no limit."""
        low = _version(oldest) if oldest else None
        # Version 18 as the newest one includes 18.7.
        high = (*_version(newest)[: newest.count(".") + 1], 999, 999) if newest else None
        if low and high and low > high:
            raise SupervisorError("The newest version of iOS is older than the oldest one.")
        found: list[str] = []
        for part in self.parts():
            kind = self.kind(part.number)
            if kind is None:
                continue
            label = kind.label if part.number else "General"
            if limits := _limits(kind, low, high):
                found.append(f"{label}: {limits}")
            for field, _ in _used(kind.fields, self.settings(part.number)):
                if limits := _limits(field, low, high):
                    found.append(f"{label}: {field.label}: {limits}")
        return [*dict.fromkeys(found)]


def _version(text: str) -> tuple[int, ...]:
    if not VERSION.fullmatch(text):
        raise SupervisorError(f"This is not a version of iOS: {text}. Write for example 17 or 17.4.")
    numbers = [int(number) for number in text.split(".")]
    return tuple([*numbers, 0, 0][:3])


def _limits(item: Field | Kind, low: tuple[int, ...] | None, high: tuple[int, ...] | None) -> str:
    if low and item.introduced and _version(item.introduced) > low:
        return f"iOS {item.introduced} or later."
    if high and item.removed and _version(item.removed) <= high:
        return f"Removed in iOS {item.removed}."
    if high and item.deprecated and _version(item.deprecated) <= high:
        return f"Deprecated since iOS {item.deprecated}."
    return ""


def _used(fields: tuple[Field, ...], settings: dict[str, Any]) -> Iterator[tuple[Field, Any]]:
    """Each field that has a value, also in groups and lists."""
    for field in fields:
        value = settings.get(field.key)
        if value is None:
            continue
        yield field, value
        if field.type == "group" and isinstance(value, dict):
            yield from _used(field.fields, cast(dict[str, Any], value))
        elif field.item is not None and isinstance(value, list):
            for entry in cast(list[Any], value):
                yield from _used((field.item,), {field.item.key: entry})


def _replace_texts(value: Any, texts: dict[str, str]) -> Any:
    """A copy in which each text that is a key of `texts` has its new value."""
    match value:
        case str():
            return texts.get(value, value)
        case dict():
            return {key: _replace_texts(item, texts) for key, item in cast(dict[str, Any], value).items()}
        case list():
            return [_replace_texts(item, texts) for item in cast(list[Any], value)]
        case _:
            return deepcopy(value)


def read_settings(content: bytes, name: str = "") -> list[dict[str, Any]]:
    """The groups of settings in a profile, a property list or JSON.

    A file with only the values does not say what they are. Then `name` is a kind or a payload type.
    """
    if envelope.is_signed(content):
        return Profile.load(content, signed=True).groups
    try:
        # A property list never starts with a brace.
        found = json.loads(content) if content.lstrip().startswith(b"{") else _parse_plist(content)
        plistlib.dumps(found)
    except (SupervisorError, ValueError, TypeError, OverflowError, RecursionError) as error:
        raise SupervisorError(f"{NO_SETTINGS} It is not a property list or JSON.") from error
    if not isinstance(found, dict):
        raise SupervisorError(NO_SETTINGS)
    settings = cast(dict[str, Any], found)
    match settings.get("PayloadType"):
        case "Configuration":
            return Profile.from_content(settings).groups
        case str():
            return [settings]
        case None:
            kinds = payloads.kinds().values()
            kind = next((kind for kind in kinds if name and name in (kind.name, kind.payload_type)), None)
            if kind is None:
                raise SupervisorError("The settings have no PayloadType, so give their kind.")
            return [{"PayloadType": kind.payload_type, "PayloadDisplayName": kind.label} | settings]
        case _:
            raise SupervisorError(NO_SETTINGS)


def describe_settings(settings: list[dict[str, Any]]) -> list[Part]:
    """The titles and details of settings that are not in a profile yet."""
    content = {"PayloadType": payloads.general().payload_type, "PayloadContent": settings}
    return Profile.from_content(content).parts()[1:]


def _missing(fields: tuple[Field, ...], settings: dict[str, Any]) -> list[str]:
    return [name for field in fields for name in _missing_in(field, settings.get(field.key))]


def _missing_in(field: Field, value: Any) -> Iterator[str]:
    if field.type == "group":
        if isinstance(value, dict) or field.required:
            inner = _missing(field.fields, cast(dict[str, Any], value) if isinstance(value, dict) else {})
            # A required group without required fields can only be missing as a whole.
            yield from [f"{field.label} › {name}" for name in inner] or ([field.label] if value is None else [])  # noqa: RUF001
    elif value is None or value == "":
        if field.required:
            yield field.label
    elif field.item is not None and field.has_parts and isinstance(value, list):
        for index, entry in enumerate(cast(list[Any], value), start=1):
            yield from (f"{field.label} {index} › {name}" for name in _missing((field.item,), {field.item.key: entry}))  # noqa: RUF001


def _visible(key: str, value: Any) -> Any:
    match value:
        case str() if SECRET.search(key):
            return "(hidden)"
        case bytes():
            return f"({len(value)} bytes)"
        case datetime.datetime():
            return value.isoformat()
        case dict():
            return {name: _visible(name, item) for name, item in cast(dict[str, Any], value).items()}
        case list():
            return [_visible(key, item) for item in cast(list[Any], value)]
        case _:
            return value


def _common_name(content: Any) -> str:
    """The name in a certificate, if the settings contain one."""
    if not isinstance(content, bytes):
        return ""
    try:
        names = x509.load_der_x509_certificate(content).subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    except DAMAGED_CERTIFICATE:
        return ""
    return str(names[0].value) if names else ""


def save(profile: Profile, path: Path) -> None:
    """A profile can contain passwords, so only the owner can read it."""
    private_files.replace(path, profile.dump())

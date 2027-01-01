# ABOUTME: Reads contacts from vCard files of version 2.1, 3.0 and 4.0, as other programs write them.
# ABOUTME: The names of the fields and types are the names in the sync records of the device.
import datetime
import quopri
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

from idevice_configurator.errors import SupervisorError

NAME_PARTS = ("last name", "first name", "middle name", "title", "suffix")
ORGANIZATION_PARTS = ("company name", "department")
ADDRESS_PARTS = ("", "", "street", "city", "state", "postal code", "country")
TEXTS = {"TITLE": "job title", "NICKNAME": "nickname", "NOTE": "notes"}


class Value(NamedTuple):
    type: str
    value: str


@dataclass
class Contact:
    fields: dict[str, str] = field(default_factory=dict[str, str])
    birthday: datetime.date | None = None
    phones: list[Value] = field(default_factory=list[Value])
    emails: list[Value] = field(default_factory=list[Value])
    addresses: list[tuple[str, dict[str, str]]] = field(default_factory=list[tuple[str, dict[str, str]]])


class _Line(NamedTuple):
    name: str
    parameters: set[str]
    value: str


def _lines(text: str) -> Iterator[_Line]:
    """The properties, with folded lines joined and quoted-printable text decoded."""
    waiting = iter(re.split(r"\r\n|\r|\n", re.sub(r"(?:\r\n|\r|\n)[ \t]", "", text)))
    for line in waiting:
        head, colon, value = _split_head(line)
        if not colon:
            continue
        name, *parameters = head.upper().split(";")
        words = {word for item in parameters for word in item.rpartition("=")[2].replace('"', "").split(",")}
        if "QUOTED-PRINTABLE" in words:
            while value.endswith("="):  # a soft line break
                value = value[:-1] + next(waiting, "")
            charset = next((item[8:] for item in parameters if item.startswith("CHARSET=")), "UTF-8")
            value = _decoded(quopri.decodestring(value.encode()), charset)
        yield _Line(name.rpartition(".")[2], words, value)  # Apple writes item1.TEL


def _split_head(line: str) -> tuple[str, str, str]:
    """Split at the first colon that is not in quotes."""
    match = re.match(r'((?:[^":]|"[^"]*")*)(:)(.*)', line)
    return (match[1], match[2], match[3]) if match else (line, "", "")


def _decoded(data: bytes, charset: str) -> str:
    try:
        text = data.decode(charset)
        text.encode()  # some encodings give characters that no other program accepts
    except (LookupError, ValueError) as error:
        raise SupervisorError("The vCard file has text in an unknown encoding.") from error
    return text


def _plain(value: str) -> str:
    return re.sub(r"\\(.)", lambda match: "\n" if match[1] in "nN" else match[1], value).strip()


def _parts(names: tuple[str, ...], value: str) -> dict[str, str]:
    """The parts of a value between semicolons. A backslash before a semicolon makes it normal text."""
    values = (_plain(part) for part in re.findall(r"(?:^|;)((?:\\.|[^;\\])*)", value))
    return {name: part for name, part in zip(names, values, strict=False) if name and part}


def _phone_type(words: set[str]) -> str:
    place = "home" if "HOME" in words else "work" if "WORK" in words else ""
    if "FAX" in words:
        return f"{place or 'home'} fax"
    if words & {"CELL", "IPHONE"}:
        return "mobile"
    return next((word.lower() for word in ("PAGER", "MAIN") if word in words), place or "other")


def _place(words: set[str]) -> str:
    return "home" if "HOME" in words else "work" if "WORK" in words else "other"


def _birthday(value: str) -> datetime.date | None:
    """A date without a year is not a date for the device."""
    match = re.match(r"(\d{4})-?(\d\d)-?(\d\d)", value)
    try:
        return datetime.date(*(int(part) for part in match.groups())) if match else None
    except ValueError:
        return None


def _contact(lines: list[_Line]) -> Contact:
    contact = Contact()
    full_name = ""
    for name, words, value in lines:
        match name:
            case "N":
                contact.fields |= _parts(NAME_PARTS, value)
            case "FN":
                full_name = _plain(value)
            case "ORG":
                contact.fields |= _parts(ORGANIZATION_PARTS, value)
            case "BDAY":
                contact.birthday = _birthday(value)
            case "TEL" if number := _plain(value).removeprefix("tel:"):
                contact.phones.append(Value(_phone_type(words), number))
            case "EMAIL" if address := _plain(value):
                contact.emails.append(Value(_place(words), address))
            case "ADR" if parts := _parts(ADDRESS_PARTS, value):
                contact.addresses.append((_place(words), parts))
            case _ if name in TEXTS and (text := _plain(value)):
                contact.fields[TEXTS[name]] = text
            case _:
                pass
    named = contact.fields.keys() & set(NAME_PARTS)
    if full_name and not named and full_name != contact.fields.get("company name"):
        contact.fields["first name"] = full_name
    return contact


def parse(content: bytes) -> list[Contact]:
    contacts: list[Contact] = []
    lines: list[_Line] | None = None
    for line in _lines(_decoded(content, "utf-8-sig")):
        match line.name, line.value.strip().upper():
            case "BEGIN", "VCARD":
                lines = []
            case "END", "VCARD" if lines is not None:
                contacts.append(_contact(lines))
                lines = None
            case _ if lines is not None:
                lines.append(line)
            case _:
                pass
    found = [contact for contact in contacts if contact != Contact()]
    if lines is not None or not found:
        raise SupervisorError("The file is not a complete vCard file with contacts.")
    return found

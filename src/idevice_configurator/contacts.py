# ABOUTME: Reads the contacts on a device, and adds the contacts of a vCard file, through the sync protocol of iTunes.
# ABOUTME: It changes and deletes no contact, and leaves out contacts that the device already has.
import datetime
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from pymobiledevice3.lockdown import LockdownClient
from pymobiledevice3.services.mobilesync import ENTITY_NAME_KEY, MobileSyncService

from idevice_configurator import exports, formats, vcard
from idevice_configurator.errors import SupervisorError
from idevice_configurator.vcard import Contact

DATA_CLASS = "com.apple.Contacts"
ENTITY = "com.apple.contacts."

Records = dict[str, dict[str, Any]]
Key = tuple[tuple[str, ...], frozenset[str], frozenset[str]]


def _records(number: int, contact: Contact) -> Records:
    """The contact and its values. Each value is a record that names the contact it belongs to."""
    owner = f"contact-{number}"
    person = {"first name", "last name"} & contact.fields.keys()
    company = "company name" in contact.fields and not person
    main: dict[str, Any] = {
        ENTITY_NAME_KEY: f"{ENTITY}Contact",
        **contact.fields,
        "display as company": "company" if company else "person",
    }
    if contact.birthday is not None:
        # At noon, the day is the same in almost all time zones.
        main["birthday"] = datetime.datetime.combine(contact.birthday, datetime.time(12))
    values = [
        *(("Phone Number", kind, {"value": value}) for kind, value in contact.phones),
        *(("Email Address", kind, {"value": value}) for kind, value in contact.emails),
        *(("Street Address", kind, parts) for kind, parts in contact.addresses),
    ]
    return {owner: main} | {
        f"{owner}-{index}": {ENTITY_NAME_KEY: f"{ENTITY}{entity}", "contact": [owner], "type": kind, **parts}
        for index, (entity, kind, parts) in enumerate(values)
    }


def _keys(records: Mapping[str, Mapping[str, Any]]) -> dict[str, Key]:
    """What makes contacts equal: the names, the numbers without their punctuation, and the email addresses."""
    phones: defaultdict[str, set[str]] = defaultdict(set)
    emails: defaultdict[str, set[str]] = defaultdict(set)
    for record in records.values():
        for owner in record.get("contact", []):
            if record[ENTITY_NAME_KEY] == f"{ENTITY}Phone Number":
                phones[owner].add(re.sub(r"[^\d+*#]", "", str(record.get("value", ""))))
            elif record[ENTITY_NAME_KEY] == f"{ENTITY}Email Address":
                emails[owner].add(str(record.get("value", "")).casefold())
    return {
        identifier: (
            tuple(str(record.get(name, "")) for name in ("first name", "last name", "company name")),
            frozenset(phones[identifier]),
            frozenset(emails[identifier]),
        )
        for identifier, record in records.items()
        if record[ENTITY_NAME_KEY] == f"{ENTITY}Contact"
    }


def _missing(contacts: Iterable[Contact], known: set[Key]) -> list[Records]:
    missing: list[Records] = []
    for number, contact in enumerate(contacts):
        records = _records(number, contact)
        (key,) = _keys(records).values()
        if key not in known:
            known.add(key)
            missing.append(records)
    return missing


async def add(lockdown: LockdownClient, content: bytes) -> tuple[int, int]:
    """Add the contacts of a vCard file. Returns the numbers of added contacts and of contacts that already exist."""
    contacts = vcard.parse(content)
    async with MobileSyncService(lockdown) as service:
        known = set(_keys(await service.get_all_records(DATA_CLASS)).values())
        missing = _missing(contacts, known)
        if missing:
            changes = {identifier: record for records in missing for identifier, record in records.items()}
            added = await service.push_changes(DATA_CLASS, changes)
            if not changes.keys() <= added.keys():
                raise SupervisorError("The device did not confirm all contacts. Look at the contacts on the device.")
    return len(missing), len(contacts) - len(missing)


async def read(lockdown: LockdownClient) -> list[dict[str, Any]]:
    """The contacts on the device, in the form of the contacts in a backup, so the same export formats work."""
    async with MobileSyncService(lockdown) as service:
        records = await service.get_all_records(DATA_CLASS)
    found: dict[str, dict[str, Any]] = {
        identifier: {
            "first_name": str(record.get("first name", "")),
            "last_name": str(record.get("last name", "")),
            "organization": str(record.get("company name", "")),
            "phones": [],
            "emails": [],
        }
        for identifier, record in records.items()
        if record[ENTITY_NAME_KEY] == f"{ENTITY}Contact"
    }
    lists = {f"{ENTITY}Phone Number": "phones", f"{ENTITY}Email Address": "emails"}
    for record in records.values():
        if name := lists.get(record[ENTITY_NAME_KEY]):
            for owner in found.keys() & set(record.get("contact", [])):
                found[owner][name].append(str(record.get("value", "")))
    return list(found.values())


async def save(lockdown: LockdownClient, output: Path) -> int:
    """Write the contacts to a file that only the owner can read. The suffix selects the format."""
    formats.require_format("contacts", output.suffix)
    found = await read(lockdown)
    exports.write_new_private_file(output, formats.render("contacts", found, output.suffix))
    return len(found)


def count(number: int) -> str:
    return f"{number} contact" if number == 1 else f"{number} contacts"


def describe_added(added: int, existing: int) -> str:
    skipped = f" {count(existing)} already exist{'s' if existing == 1 else ''}." if existing else ""
    return f"Added {count(added)}.{skipped}"

# ABOUTME: The idevice-configurator command: parses arguments, calls the modules and prints the results.
# ABOUTME: Results go to stdout, as text or JSON. Prompts, progress and errors go to stderr.
import argparse
import asyncio
import dataclasses
import errno
import getpass
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import signal
import sys
import tempfile
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Sequence
from contextlib import aclosing, asynccontextmanager, contextmanager
from datetime import date
from pathlib import Path
from typing import Any, cast

from pymobiledevice3.exceptions import ConnectionFailedToUsbmuxdError
from pymobiledevice3.lockdown import LockdownClient, TcpLockdownClient
from pymobiledevice3.services.afc import AfcService
from pymobiledevice3.services.installation_proxy import InstallationProxyService

from idevice_configurator import (
    automatic,
    backups,
    blueprints,
    checks,
    contacts,
    details,
    device,
    device_files,
    device_tools,
    editor,
    envelope,
    exports,
    formats,
    former_name,
    hardware,
    identity,
    ios_update,
    move,
    music,
    passcode,
    payloads,
    photos,
    pictures,
    private_files,
    profile_search,
    profiles,
    provisioning,
    schedule,
    screen,
    signing,
    store,
    supervision,
    table,
    traffic,
)
from idevice_configurator.backup_reader import Backup, is_encrypted
from idevice_configurator.errors import REPORTED, SupervisorError, describe
from idevice_configurator.gui import settings
from idevice_configurator.streams import open_closed_streams

INFO_KEYS = ("DeviceName", "ProductType", "ProductVersion", "BuildVersion", "SerialNumber", "UniqueDeviceID")

# AmountDataAvailable is the space that is free now. TotalDataAvailable also counts space that iOS can empty.
STORAGE_KEYS = ("TotalDataCapacity", "TotalDataAvailable", "AmountDataAvailable")

# The words of the options, and the names of the filters in the desktop app.
PHOTO_KINDS = {"photos": "Photos", "live": "Live Photos", "videos": "Videos", "screenshots": "Screenshots"}

RECORDS = {
    "messages": "messages",
    "whatsapp": "WhatsApp messages",
    "contacts": "contacts",
    "calls": "the call history",
    "voicemail": "voicemail",
    "voice-memos": "voice memos",
    "notes": "notes",
    "calendar": "calendar events",
    "reminders": "reminders",
    "wallet": "Wallet passes",
    "safari-history": "the Safari history",
    "safari-bookmarks": "Safari bookmarks",
}

NO_DEVICE = "No device is attached. Connect it by USB and unlock it."
REPLACE = "replace files that exist"
EXPERIMENTAL = "Experimental: this was never tested on a real device. Keep a complete backup."
WATCH_SECONDS = 10  # iOS measures the battery again about every 20 seconds
PICTURE_EDGE = 2560
SPEED_SECONDS = 0.5
ASK_SECONDS = 5  # how often `connection --watch` asks the device
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")

Arguments = argparse.Namespace


def printable(text: str) -> str:
    """Names come from devices and backups, so they must not control the terminal, or break the encoding."""
    return CONTROL.sub(" ", text).encode(errors="backslashreplace").decode()


class OutputError(Exception):
    """The output cannot be written. This is a type of its own, because devices and files cause the same errors."""

    def __init__(self, reason: OSError) -> None:
        super().__init__(str(reason))
        self.reason = reason


def say(text: str, *, end: str = "\n", flush: bool = False) -> None:
    try:
        print(text, end=end, flush=flush)
    except OSError as error:
        raise OutputError(error) from error


def note(message: str) -> None:
    """One line. A name with a line break must not look like another message."""
    print(printable(message), file=sys.stderr)


def show(arguments: Arguments, value: Any, *, empty: str = "", shorten: bool = False, below: bool = False) -> None:
    """Print a mapping or a list of mappings, as JSON or as text.

    A list has aligned columns in a terminal, and tabs between the values for other programs.
    `empty` is the message for a list without rows. With `shorten`, the rows of a terminal are cut at its width.
    With `below`, a terminal shows the last value on a line of its own.
    """
    if arguments.json:
        text = json.dumps(value, ensure_ascii=False, indent=2).encode(errors="backslashreplace").decode()
        # JSON escapes only the control characters below 0x20.
        say(re.sub(r"[\x7f-\x9f]", lambda match: f"\\u{ord(match[0]):04x}", text))
    elif isinstance(value, dict):
        for key, item in value.items():  # pyright: ignore[reportUnknownVariableType]
            say(printable(f"{key}: {item}"))
    else:
        rows = [[printable(str(item)) for item in row.values()] for row in value]
        if not rows and empty:
            note(empty)
        if sys.stdout.isatty():
            lines = table.lines(rows, width=shutil.get_terminal_size().columns if shorten else None, below=below)
        else:
            lines = ["\t".join(row) for row in rows]
        for line in lines:
            say(line)


def ask_password(prompt: str) -> str:
    """Never a command-line option, because other users can see those in the process list."""
    if sys.stdin.isatty():
        try:
            return getpass.getpass(f"{prompt}: ")
        except EOFError as error:
            raise SupervisorError("No password was given.") from error
    return sys.stdin.readline().rstrip("\n")


def backup_password(directory: Path) -> str:
    return ask_password("Backup password") if is_encrypted(directory) else ""


def chosen_identity(arguments: Arguments) -> identity.Identity | None:
    return identity.load(arguments.identity) if arguments.identity else None


def require_confirmation(arguments: Arguments, udid: str | None) -> None:
    if arguments.confirm != udid:
        raise SupervisorError(f"--confirm does not match the attached device. Its UDID is {udid}.")


# Devices and supervision


async def devices(arguments: Arguments) -> None:
    if arguments.known:
        rows = [{"udid": udid, "name": name} for udid, name in settings.load().devices.items()]
        show(arguments, rows, empty="The desktop app did not connect to a device yet.")
        return
    show(arguments, [{"udid": udid} for udid in await device.attached_udids()], empty=NO_DEVICE)


async def info(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        storage = await lockdown.get_value(domain="com.apple.disk_usage")
        values = {key: lockdown.all_values.get(key) for key in INFO_KEYS}
        values["MarketingName"] = device_tools.model_name(lockdown)
        show(arguments, values | {key: storage.get(key) for key in STORAGE_KEYS})


async def storage(arguments: Arguments) -> None:
    """The space by type. The device needs some seconds to count it, and an old one does not give the types."""
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        space = await lockdown.get_value(domain="com.apple.disk_usage")
        types = await device_tools.storage_types(lockdown)
    capacity, free = int(space.get("TotalDataCapacity", 0)), device_tools.free_space(space)
    values = {"capacity": capacity, "free": free, **types}
    show(arguments, values | ({"other": max(0, capacity - free - sum(types.values()))} if types else {}))


async def connection(arguments: Arguments) -> None:
    """Show the response time. With --watch, continue after a lost connection, and count the losses."""
    lost, connected = 0, False
    while True:
        try:
            async with device.connect(arguments.udid, host=arguments.host) as lockdown:
                arguments.udid, connected = str(lockdown.udid), True
                kind = "Wi-Fi" if isinstance(lockdown, TcpLockdownClient) else "Cable"
                while True:
                    response = await device.ask(lockdown) * 1000
                    show(arguments, [{"type": kind, "response_ms": f"{response:.1f}", "lost": lost}])
                    say("", end="", flush=True)
                    if not arguments.watch:
                        return
                    await asyncio.sleep(ASK_SECONDS)
        except REPORTED as error:  # after a pulled cable the library reports that the device is not found
            if not (arguments.watch and connected):
                raise
            lost += 1
            note(f"The connection is lost: {describe(error)}")
            await asyncio.sleep(ASK_SECONDS)


async def settings_show(arguments: Arguments) -> None:
    found = settings.load()
    show(
        arguments,
        {
            "backup_folder": found.directory or str(Path.home() / "iPhone Backups"),
            "keep_awake": found.keep_awake,
            "nerd_stats": found.nerd_stats,
        },
    )


async def settings_set(arguments: Arguments) -> None:
    found = settings.load()
    if arguments.backup_folder is not None:
        found.directory = str(arguments.backup_folder.absolute())
    if arguments.keep_awake is not None:
        found.keep_awake = arguments.keep_awake == "on"
    if arguments.nerd_stats is not None:
        found.nerd_stats = arguments.nerd_stats == "on"
    settings.save(found)
    note("Saved. The desktop app reads its settings when it starts.")


async def read_usbmuxd() -> str:
    try:
        return f"running, attached devices: {len(await device.attached_udids())}"
    except ConnectionFailedToUsbmuxdError:
        return "not running"


def show_details(arguments: Arguments, found: Sequence[details.Detail], *, private: bool) -> None:
    """A value that is private, or that this tool does not know, is only a word. People share such lists."""
    rows = [dataclasses.asdict(detail) for detail in found]
    if not private:
        rows = [row | {"value": "hidden"} if row["private"] else row for row in rows]
    if not arguments.json:
        rows = [{key: row[key] for key in ("group", "name", "key", "value")} for row in rows]
        rows = [row | {"key": "" if row["key"] == row["name"] else row["key"]} for row in rows]
    show(arguments, rows)


async def show_all_details(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        response = f"{await device.ask(lockdown) * 1000:.1f} ms"
        address = lockdown.hostname if isinstance(lockdown, TcpLockdownClient) else ""
        status = await supervision.status(lockdown)
        found = [
            details.Detail("Connection", "Type", "Type", "Wi-Fi" if address else "Cable"),
            details.Detail("Connection", "Response time", "Response time", response),
            details.Detail("Security", "Supervised", "Supervised", "Yes" if status.supervised else "No"),
            *await details.device(lockdown),
            *await hardware.read(lockdown),
        ]
        if address:
            found.append(details.Detail("Connection", "Address", "Address", address, private=True))
    found += [*details.versions(), details.Detail("App", "usbmuxd", "usbmuxd", await read_usbmuxd())]
    show_details(arguments, details.in_order(found), private=arguments.private)
    if not arguments.private:
        note("Private and unknown values are hidden. To see them, use --private.")


async def pair(arguments: Arguments) -> None:
    supervisor = chosen_identity(arguments)
    async with device.connect(arguments.udid, pair=supervisor is None, host=arguments.host) as lockdown:
        if supervisor is not None:
            await device.pair_supervised(lockdown, supervisor)
    note("Paired.")


async def wifi(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        if arguments.action == "status":
            show(arguments, {"wifi_connections": await lockdown.get_enable_wifi_connections()})
        else:
            await lockdown.set_enable_wifi_connections(arguments.action == "on")


async def identity_create(arguments: Arguments) -> None:
    created = identity.create(arguments.name, arguments.organization)
    note(f"Created {created.path}. Keep a copy: without it you cannot manage the devices it supervises.")


async def identity_list(arguments: Arguments) -> None:
    rows = [{"name": i.name, "organization": i.organization, "path": str(i.path)} for i in identity.list_all()]
    show(arguments, rows, empty="No identities. Create one with 'identity create'.")


async def identity_show(arguments: Arguments) -> None:
    found = identity.load(arguments.name)
    certificate, fingerprint = identity.describe(arguments.name).split("\n")
    values = {"name": found.name, "organization": found.organization, "path": str(found.path)}
    show(arguments, values | {"valid_until": certificate.split()[-1], "sha256": fingerprint.split()[-1]})


async def status(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        show(arguments, dataclasses.asdict(await supervision.status(lockdown)))


async def supervise(arguments: Arguments) -> None:
    supervisor = identity.load(arguments.identity)
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await supervision.supervise(lockdown, supervisor, activate=arguments.activate)
    note(f"The device is supervised by {supervisor.organization}.")


async def erase(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        require_confirmation(arguments, lockdown.udid)
        await supervision.erase(lockdown)
    note("The device is erasing itself.")


# Profiles


async def profile_list(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        show(
            arguments,
            [dataclasses.asdict(profile) for profile in await supervision.list_profiles(lockdown)],
            empty="No profiles on the device.",
        )


async def profile_install(arguments: Arguments) -> None:
    supervisor = chosen_identity(arguments)
    content = arguments.file.read_bytes()
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await supervision.install_profile(lockdown, content, supervisor)
    note("Installed." if supervisor else "Sent. Now approve the profile in the device's Settings app.")


async def wallpaper(arguments: Arguments) -> None:
    supervisor = identity.load(arguments.identity)
    image = arguments.file.read_bytes()
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await supervision.set_wallpaper(lockdown, image, arguments.screen, supervisor)
    note("The wallpaper is set.")


async def passcode_save_token(arguments: Arguments) -> None:
    supervisor = identity.load(arguments.identity)
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        path = await passcode.save_token(lockdown, supervisor)
    note(f"Saved {path}. This file and the identity together can remove the passcode, so keep both secret.")


async def passcode_clear(arguments: Arguments) -> None:
    supervisor = identity.load(arguments.identity)
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        require_confirmation(arguments, lockdown.udid)
        await passcode.clear(lockdown, supervisor)
    note("The passcode is removed. If the device is no longer paired, run 'pair --identity'.")


async def store_search(arguments: Arguments) -> None:
    show(arguments, await store.search(arguments.term), empty="No apps found.")


async def store_download(arguments: Arguments) -> None:
    await store.download(arguments.identifier, arguments.file, purchase=arguments.purchase, interactive=True)
    note(f"Saved {arguments.file}. The file can name your Apple Account, so do not share it.")


async def store_install(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        with tempfile.TemporaryDirectory(prefix="idevice-configurator-") as folder:
            file = Path(folder, "app.ipa")
            await store.download(arguments.identifier, file, purchase=arguments.purchase, interactive=True)
            async with InstallationProxyService(lockdown) as service:
                await service.install_from_local(file)
    note("Installed.")


async def provisioning_list(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        show(
            arguments,
            [dataclasses.asdict(profile) for profile in await provisioning.list_all(lockdown)],
            empty="No provisioning profiles on the device.",
        )


async def provisioning_install(arguments: Arguments) -> None:
    content = arguments.file.read_bytes()
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await provisioning.install(lockdown, content)
    note("Installed.")


async def provisioning_remove(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await provisioning.remove(lockdown, arguments.uuid)
    note("Removed.")


async def profile_remove(arguments: Arguments) -> None:
    supervisor = chosen_identity(arguments)
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await supervision.remove_profile(lockdown, arguments.identifier, supervisor)
    note("Removed.")


async def profile_restrictions(arguments: Arguments) -> None:
    content = profiles.restrictions(arguments.deny, arguments.force)
    exports.write_private_file(arguments.output, content, replace=arguments.replace)


async def profile_restriction_keys(arguments: Arguments) -> None:
    del arguments
    say("\n".join(sorted(profiles.DENY_KEYS | profiles.FORCE_KEYS)))


async def profile_kiosk(arguments: Arguments) -> None:
    content = profiles.kiosk(arguments.bundle_identifier)
    exports.write_private_file(arguments.output, content, replace=arguments.force)


async def profile_wifi(arguments: Arguments) -> None:
    password = ask_password("Wi-Fi password, or nothing for an open network")
    content = profiles.wifi(arguments.ssid, password, hidden=arguments.hidden)
    exports.write_new_private_file(arguments.output, content)


def apply_changes(profile: editor.Profile, number: int, changes: Sequence[str], raw: Path | None) -> None:
    """Set the fields from KEY=VALUE. A password has only its KEY, and the command asks for it."""
    if raw is not None:
        profile.set_raw(number, raw.read_bytes())
    values: dict[str, str | bytes] = {}
    for change in changes:
        path, given, value = change.partition("=")
        field = profile.field(number, path)
        if field.type == "password":
            if given and value:
                raise SupervisorError(
                    f"Write only {path}. The command asks for it, because others can see its options."
                )
            values[path] = "" if given else ask_password(field.label)
        elif not given:
            raise SupervisorError(f"{path}: write it as KEY=VALUE.")
        elif field.type in (*payloads.FILES, "plist") and value:
            values[path] = Path(value).read_bytes()
        elif path in values and field.type in ("list", "map"):
            values[path] = f"{values[path]}\n{value}"
        else:
            values[path] = value
    for path, value in values.items():
        profile.set(number, path, value)


def save_complete(profile: editor.Profile, path: Path) -> None:
    if problems := profile.problems():
        raise SupervisorError(" ".join(problems))
    editor.save(profile, path)


async def profile_create(arguments: Arguments) -> None:
    exports.write_new_private_file(arguments.file, editor.Profile.create(arguments.name).dump())
    note("Now add settings with 'profile add'. 'profile kinds' lists the kinds.")


def field_rows(fields: Sequence[payloads.Field], path: str = "") -> Generator[dict[str, str]]:
    """All the fields that take a value. The number 0 in a key is the first entry of a list."""
    for field in fields:
        key = f"{path}{field.key}"
        if field.type == "group":
            yield from field_rows(field.fields, f"{key}.")
        elif field.item is not None and field.has_parts:
            yield from field_rows([dataclasses.replace(field.item, key="0")], f"{key}.")
        else:
            yield {
                "key": key,
                "values": editor.describe_values(field),
                "required": "required" if field.required else "",
                "label": field.label,
                "text": " ".join(part for part in (payloads.notes(field), field.text) if part),
            }


async def profile_kinds(arguments: Arguments) -> None:
    kinds = payloads.kinds() | {"general": payloads.general()}
    if arguments.kind is None:
        rows = [{"kind": name, "label": k.label, "text": f"{payloads.notes(k)} {k.text}"} for name, k in kinds.items()]
        show(arguments, rows, shorten=True)
    elif arguments.kind in kinds:
        show(arguments, list(field_rows(kinds[arguments.kind].every)), shorten=True, below=True)
    else:
        raise SupervisorError(f"Unknown kind of settings: {arguments.kind}. 'profile kinds' lists them.")


def note_if_signed(content: bytes) -> None:
    if envelope.is_signed(content):
        note("The profile is signed. The signature was not checked.")


def read_profile(file: Path) -> editor.Profile:
    content = file.read_bytes()
    profile = editor.Profile.load(content, signed=True)
    note_if_signed(content)
    return profile


def read_profile_to_change(file: Path) -> editor.Profile:
    content = file.read_bytes()
    if envelope.is_signed(content):
        raise SupervisorError(
            "The profile is signed, and a change breaks the signature. "
            "Write an unsigned copy with 'profile unsign', and change the copy."
        )
    return editor.Profile.load(content)


async def profile_show(arguments: Arguments) -> None:
    profile = read_profile(arguments.file)
    rows = [
        {
            "number": part.number,
            "kind": part.kind,
            "title": part.title,
            "uuid": str(profile.settings(part.number).get("PayloadUUID", "")),
            "settings": profile.visible(part.number),
        }
        for part in profile.parts()
    ]
    show(arguments, rows, empty="No settings. Add them with 'profile add'.")


async def profile_add(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    number = profile.add(arguments.kind)
    apply_changes(profile, number, arguments.changes, arguments.raw)
    save_complete(profile, arguments.file)
    note(f"Added with number {number}.")


async def profile_edit(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    apply_changes(profile, arguments.number, arguments.changes, arguments.raw)
    editor.save(profile, arguments.file)
    for problem in profile.problems():
        note(problem)


async def profile_drop(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    profile.drop(arguments.number)
    editor.save(profile, arguments.file)


async def profile_raise(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    above, _, last = arguments.key.rpartition(".")
    if not above or not last.isdecimal():
        raise SupervisorError("Name an entry of a list. The key ends with its number, for example Pages.1.")
    entries = profile.value(arguments.number, above)
    if not isinstance(entries, list) or not 0 < int(last) < len(cast(list[Any], entries)):
        raise SupervisorError(f"{arguments.key} is the first entry already, or it does not exist.")
    profile.raise_entry(arguments.number, arguments.key)
    editor.save(profile, arguments.file)


async def profile_search_settings(arguments: Arguments) -> None:
    rows = [
        {
            "number": "" if result.part is None else result.part,
            "kind": result.kind,
            "key": result.path,
            "used": "used" if result.used else "",
            "label": result.title,
            "text": f"{result.place} {result.detail}".strip(),
        }
        for result in profile_search.find(read_profile(arguments.file), arguments.text)
    ]
    show(arguments, rows, empty="No setting has this name.", shorten=True, below=True)


async def profile_import(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    source = arguments.source.read_bytes()
    try:
        found = editor.read_settings(source, arguments.kind or arguments.source.stem)
    except SupervisorError as error:
        hint = "" if arguments.kind else " If the file has only values, use --kind."
        raise SupervisorError(f"{error}{hint}") from error
    note_if_signed(source)
    wanted: list[int] = arguments.numbers
    for number in wanted:
        if not 0 < number <= len(found):
            raise SupervisorError(f"The file has no settings with number {number}.")
    numbers = profile.insert([found[number - 1] for number in wanted] if wanted else found)
    editor.save(profile, arguments.file)
    note(f"Imported with the numbers {', '.join(map(str, numbers))}." if numbers else "The file has no settings.")
    for problem in profile.problems():
        note(problem)


async def profile_export(arguments: Arguments) -> None:
    profile = read_profile(arguments.file)
    content = profile.export(arguments.number, arguments.output.suffix.lower())
    exports.write_new_private_file(arguments.output, content)
    note("Exported. The file can contain passwords.")


async def profile_duplicate(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    number = profile.duplicate(arguments.number)
    editor.save(profile, arguments.file)
    note(f"The copy has the number {number}.")


async def profile_renew(arguments: Arguments) -> None:
    profile = read_profile_to_change(arguments.file)
    profile.renew()
    editor.save(profile, arguments.file)
    note("The device installs this profile next to the earlier one, and does not replace that one.")


async def profile_check(arguments: Arguments) -> None:
    profile = read_profile(arguments.file)
    problems = [*profile.problems(), *profile.unsupported(arguments.from_ios, arguments.to_ios)]
    show(arguments, [{"problem": problem} for problem in problems])
    if problems:
        raise SupervisorError(f"The number of problems is {len(problems)}.")
    note("No problems.")


def read_signer(arguments: Arguments) -> signing.Signer:
    if arguments.identity:
        if arguments.key:
            raise SupervisorError("Use --key only with --certificate. An identity has its own key.")
        return signing.from_identity(identity.load(arguments.identity))
    try:
        return signing.read(arguments.certificate, arguments.key)
    except signing.PasswordNeededError:
        return signing.read(arguments.certificate, arguments.key, ask_password("Password of the private key"))


async def profile_sign(arguments: Arguments) -> None:
    signer = read_signer(arguments)
    exports.write_new_private_file(arguments.output, signing.sign(arguments.file.read_bytes(), signer))
    if signer.warning:
        note(signer.warning)
    note(f"Signed by {signer.name}. The device shows this as verified only if it trusts the certificate.")


async def profile_unsign(arguments: Arguments) -> None:
    signed = arguments.file.read_bytes()
    if not envelope.is_signed(signed):
        raise SupervisorError("The profile is not signed.")
    content = envelope.content(signed)
    editor.Profile.load(content)
    exports.write_new_private_file(arguments.output, content)
    note("Saved without the signature. The signature was not checked. The file can contain passwords.")


# Blueprints


async def blueprint_list(arguments: Arguments) -> None:
    show(
        arguments,
        [{"name": name, "items": len(blueprints.items(name))} for name in blueprints.names()],
        empty="No blueprints. Create one with 'blueprint create'.",
    )


async def blueprint_create(arguments: Arguments) -> None:
    note(f"Created {blueprints.create(arguments.name)}.")


async def blueprint_show(arguments: Arguments) -> None:
    rows = [{"kind": i.kind, "name": i.path.name, "path": str(i.path)} for i in blueprints.items(arguments.name)]
    show(arguments, rows, empty="The blueprint is empty. Add files with 'blueprint add'.")


async def blueprint_add(arguments: Arguments) -> None:
    for file in arguments.files:
        note(f"Added {blueprints.add(arguments.name, file).path.name}.")


async def blueprint_add_home_screen(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        content = await device_tools.save_home_screen(lockdown)
    blueprints.add_home_screen(arguments.name, content)
    note("Added the layout of the home screen.")


async def blueprint_remove(arguments: Arguments) -> None:
    blueprints.remove(arguments.name, arguments.item)


async def blueprint_delete(arguments: Arguments) -> None:
    blueprints.delete(arguments.name)


async def blueprint_apply(arguments: Arguments) -> None:
    supervisor = chosen_identity(arguments)
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await blueprints.apply(lockdown, arguments.name, supervisor, note)
    note("The blueprint is applied." if supervisor else "Done. The device can still ask you to approve a profile.")


# Apps, files and photos


# The build, the oldest iOS, the bytes of the app and of its data, and if it shares its documents.
APP_DETAILS = (
    "CFBundleVersion",
    "MinimumOSVersion",
    "DTPlatformVersion",
    "StaticDiskUsage",
    "DynamicDiskUsage",
    "UIFileSharingEnabled",
)


async def apps_list(arguments: Arguments) -> None:
    kind = "Any" if arguments.system else "User"
    async with (
        device.connect(arguments.udid, host=arguments.host) as lockdown,
        InstallationProxyService(lockdown) as service,
    ):
        apps = await service.get_apps(kind, calculate_sizes=arguments.details)
    columns = ("CFBundleDisplayName", "CFBundleShortVersionString")
    if arguments.details:
        columns += APP_DETAILS
    show(
        arguments,
        [{"identifier": key, **{c: app.get(c, "") for c in columns}} for key, app in sorted(apps.items())],
        empty="No apps.",
    )


async def apps_icon(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        found = await device_tools.icons(lockdown, [arguments.identifier])
    if not found.get(arguments.identifier):
        raise SupervisorError(f"The device gives no icon for {arguments.identifier}.")
    exports.write_new_private_file(arguments.file, found[arguments.identifier])


async def apps_install(arguments: Arguments) -> None:
    async with (
        device.connect(arguments.udid, host=arguments.host) as lockdown,
        InstallationProxyService(lockdown) as service,
    ):
        await service.install_from_local(arguments.file)


async def apps_uninstall(arguments: Arguments) -> None:
    async with (
        device.connect(arguments.udid, host=arguments.host) as lockdown,
        InstallationProxyService(lockdown) as service,
    ):
        await service.uninstall(arguments.identifier)


@asynccontextmanager
async def open_files(arguments: Arguments) -> AsyncGenerator[AfcService]:
    async with (
        device.connect(arguments.udid, host=arguments.host) as lockdown,
        device_files.open_files(lockdown, arguments.app) as service,
    ):
        yield service


async def files_ls(arguments: Arguments) -> None:
    async with open_files(arguments) as afc:
        if arguments.long:
            entries = await device_files.list_folder(afc, arguments.path)
            rows = [entry | {"folder": "folder" if entry["folder"] else "file"} for entry in entries]
            show(arguments, entries if arguments.json else rows, empty="The folder is empty.")
            return
        show(arguments, [{"name": name} for name in await afc.listdir(arguments.path)], empty="The folder is empty.")


async def files_pull(arguments: Arguments) -> None:
    async with open_files(arguments) as afc:
        await device_files.pull_to(afc, arguments.source, arguments.destination, replace=arguments.force)


async def files_push(arguments: Arguments) -> None:
    async with open_files(arguments) as afc:
        await device_files.push(afc, arguments.source, arguments.destination, replace=arguments.force)


async def files_rm(arguments: Arguments) -> None:
    async with open_files(arguments) as afc:
        await device_files.remove(afc, [arguments.path], arguments.app)


async def files_mkdir(arguments: Arguments) -> None:
    parent, name = os.path.split(arguments.path.rstrip("/"))
    async with open_files(arguments) as afc:
        await device_files.make_folder(afc, parent or "/", name)


async def files_rename(arguments: Arguments) -> None:
    async with open_files(arguments) as afc:
        await device_files.rename(afc, arguments.path, arguments.name, arguments.app)


def choose_photos(arguments: Arguments, found: Sequence[photos.Photo]) -> list[photos.Photo]:
    """The photos of these days and this kind. `names` has names or full paths, and each must exist."""
    chosen = photos.between(found, arguments.first, arguments.last)
    if arguments.kind:
        chosen = [photo for photo in chosen if photo.kind in photos.KINDS[PHOTO_KINDS[arguments.kind]]]
    names: list[str] = arguments.names
    for name in names:
        if not any(name in (photo.name, photo.path) for photo in chosen):
            raise SupervisorError(f"No photo has the name {name}, or it does not match the other options.")
    return [photo for photo in chosen if not names or photo.name in names or photo.path in names]


async def photos_list(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown, AfcService(lockdown) as afc:
        chosen = choose_photos(arguments, await photos.find(afc))
    if arguments.formats:
        rows = [{"format": name, "files": files, "bytes": size} for name, files, size in photos.formats(chosen)]
        show(arguments, rows, empty="No photos.")
        return
    show(
        arguments,
        [
            {"path": photo.path, "kind": photo.kind, "taken": f"{photo.taken:%Y-%m-%d %H:%M:%S}", "bytes": photo.size}
            | ({"files": photo.files} if arguments.json else {})
            for photo in chosen
        ],
        empty="No photos.",
    )


async def photos_copy(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown, AfcService(lockdown) as afc:
        chosen = choose_photos(arguments, await photos.find(afc))
        if not chosen:
            raise SupervisorError("No photos match.")
        with progress_line(stats=arguments.stats) as progress:
            result = await photos.copy(afc, chosen, arguments.destination, whole_percentages(progress))
    note(photos.describe_copy(result, arguments.destination))
    for path in result.unreadable:
        note(f"Not readable: {path}")


async def photos_show(arguments: Arguments) -> None:
    """A picture that any program can open, with the edits of the photo."""
    if importlib.util.find_spec("pillow_heif") is None:
        raise SupervisorError("This needs more programs. Install them with: uv sync --extra gui")
    async with device.connect(arguments.udid, host=arguments.host) as lockdown, AfcService(lockdown) as afc:
        chosen = [p for p in await photos.find(afc) if arguments.name in (p.name, p.path)]
        if not chosen:
            raise SupervisorError(f"No photo has the name {arguments.name}.")
        if len(chosen) > 1:
            raise SupervisorError(f"Several photos have this name. Use a path: {', '.join(p.path for p in chosen)}")
        if chosen[0].kind == "video":
            content = await photos.thumbnail(afc, chosen[0].path)
            if not content:
                raise SupervisorError("The device has no small picture of this video.")
        else:
            content = await pictures.decode(await photos.read_picture(afc, chosen[0]), PICTURE_EDGE)
    exports.write_new_private_file(arguments.file, content)


async def photos_pull(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown, AfcService(lockdown) as afc:
        if arguments.first is None and arguments.last is None:
            await device_files.pull(afc, photos.CAMERA_ROLL, arguments.destination, replace=arguments.force)
            return
        chosen = photos.between(await photos.find(afc), arguments.first, arguments.last)
        if not chosen:
            raise SupervisorError("No photos on the device are from this time.")
        await photos.pull(afc, chosen, arguments.destination, replace=arguments.force)


async def music_pull(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        copied, existing = await music.pull(lockdown, arguments.destination)
    skipped = f" {count_files(existing)} already exist{'s' if existing == 1 else ''}." if existing else ""
    note(f"Copied {count_files(copied)}.{skipped}")


async def contacts_add(arguments: Arguments) -> None:
    content = arguments.file.read_bytes()
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        note(contacts.describe_added(*await contacts.add(lockdown, content)))


async def contacts_save(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        note(f"Saved {contacts.count(await contacts.save(lockdown, arguments.file))}.")


# Device tools


async def battery(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        if not arguments.watch:
            show(arguments, await device_tools.battery(lockdown))
            return
        async with aclosing(hardware.watch_battery(lockdown)) as measured:
            async for found in measured:
                show_details(arguments, found, private=True)
                say("", flush=True)
                await asyncio.sleep(WATCH_SECONDS)


async def power(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await device_tools.power(lockdown, arguments.action)


async def rename(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await device_tools.rename(lockdown, arguments.name)


async def log(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        async for line in device_tools.log(lockdown, arguments.match):
            # One entry can have more than one line.
            say("\n".join("\t".join(map(printable, part.split("\t"))) for part in line.split("\n")), flush=True)


async def screen_prepare(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await screen.prepare(lockdown)
    note("The device is ready.")


async def screen_save(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown, screen.camera(lockdown) as take:
        exports.write_new_private_file(arguments.file, await take())


async def screen_watch(arguments: Arguments) -> None:
    """The first picture must not replace a file. The next ones replace it, and a viewer shows each of them."""
    async with device.connect(arguments.udid, host=arguments.host) as lockdown, screen.camera(lockdown) as take:
        exports.write_new_private_file(arguments.file, await take())
        note(f"{arguments.file} shows the screen now. Press Ctrl+C to stop.")
        while True:
            await asyncio.sleep(arguments.every)
            private_files.replace(arguments.file, await take())


async def screen_lock_screen(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        content = await device_tools.lock_screen(lockdown)
    if not content:
        raise SupervisorError("The device gives no picture of its lock screen.")
    exports.write_new_private_file(arguments.file, content)


async def crashes_pull(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        unreadable = await device_tools.pull_crashes(lockdown, arguments.destination, replace=arguments.force)
    for path in unreadable:
        note(f"Not readable: {path}")


async def home_screen_save(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        content = await device_tools.save_home_screen(lockdown)
    exports.write_private_file(arguments.file, content, replace=arguments.force)


async def home_screen_restore(arguments: Arguments) -> None:
    content = arguments.file.read_bytes()
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await device_tools.restore_home_screen(lockdown, content)


# Backups


@contextmanager
def progress_line(*, stats: bool = False) -> Generator[backups.Progress]:
    """Rewrite one line on a terminal. Elsewhere, such as in a log, write a line for each report.

    With `stats`, it also shows the speed of the services of the device.
    """
    then, before, speed = time.monotonic(), traffic.total.bytes, 0.0

    def text(percent: int) -> str:
        nonlocal then, before, speed
        now, moved = time.monotonic(), traffic.total.bytes
        if now - then >= SPEED_SECONDS:
            speed, then, before = (moved - before) / (now - then), now, moved
        return f"{percent}%  {speed / 1e6:6.1f} MB/s" if stats else f"{percent}%"

    if not sys.stderr.isatty():
        yield lambda percent: note(text(percent))
        return
    try:
        yield lambda percent: print(f"\r{text(percent)}", end="", file=sys.stderr, flush=True)
    finally:
        note("")


def whole_percentages(progress: backups.Progress) -> backups.Progress:
    """Report each percentage only one time, because a log has one line for each report."""
    last = -1

    def report(percent: int) -> None:
        nonlocal last
        if percent > last:
            last = percent
            progress(percent)

    return report


async def backup_create(arguments: Arguments) -> None:
    if arguments.scheduled:
        with progress_line(stats=arguments.stats) as progress:
            directory = await automatic.back_up(
                arguments.udid, arguments.host, arguments.directory, arguments.keep or 0, progress
            )
        note(f"Backup complete: {directory}")
        return
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        if not await backups.will_encrypt(lockdown):
            note("This backup is not encrypted, so it lacks saved passwords and Health data.")
        with progress_line(stats=arguments.stats) as progress:
            directory = await backups.create(lockdown, arguments.directory, full=arguments.full, progress=progress)
    note(f"Backup complete: {directory}")
    if arguments.keep is not None:
        note(f"Kept a copy: {backups.keep_version(directory, arguments.keep)}")


def day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("write the day like 2026-12-31") from error


def add_days(command: argparse.ArgumentParser) -> None:
    command.add_argument("--from", dest="first", type=day, metavar="DAY", help="only from this day, like 2026-12-31")
    command.add_argument("--to", dest="last", type=day, metavar="DAY", help="only up to and including this day")


def add_photo_choice(command: argparse.ArgumentParser) -> None:
    command.add_argument("names", nargs="*", metavar="NAME", help="only the photos with these names or paths")
    command.add_argument("--kind", choices=[*PHOTO_KINDS], help="only this kind of photos")
    add_days(command)


def add_record_choice(command: argparse.ArgumentParser, kind: str) -> None:
    command.set_defaults(kind=kind, chat=None, first=None, last=None)
    command.add_argument("directory", type=Path)
    if kind in exports.WITH_CHATS:
        command.add_argument("--chat", metavar="NAME", help="only the chat with this name")
    if kind in exports.WITH_DAYS:
        add_days(command)


def positive_seconds(text: str) -> float:
    try:
        seconds = float(text)
    except ValueError:
        seconds = 0.0
    if not 0 < seconds < float("inf"):
        raise argparse.ArgumentTypeError("write a number of seconds above 0")
    return seconds


def positive_number(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("the number must be at least 1")
    return int(text)


async def backup_schedule(arguments: Arguments) -> None:
    device_option = ["--udid", arguments.udid] if arguments.udid else []
    host_option = ["--host", arguments.host] if arguments.host else []
    keep = ["--keep", str(arguments.keep)] if arguments.keep else []
    folder = str(arguments.directory.absolute())
    schedule.enable([*device_option, *host_option, "backup", "create", folder, "--scheduled", *keep], arguments.every)
    note("Automatic backups are on. The device must be connected, or on the same network, at that time.")


async def backup_unschedule(arguments: Arguments) -> None:
    del arguments
    schedule.disable()
    note("Automatic backups are off.")


async def backup_status(arguments: Arguments) -> None:
    every = schedule.current()
    values = {"Schedule": every or "off", **schedule.state()}
    if last := automatic.describe_last(scheduled=every != ""):
        values["Last backup"] = last
    show(arguments, values)


async def backup_info(arguments: Arguments) -> None:
    if not arguments.directory.is_dir():
        raise SupervisorError(f"{arguments.directory} is not a folder.")
    # An interrupted backup can lack some of these files.
    if not any((arguments.directory / name).is_file() for name in ("Info.plist", "Manifest.plist", "Status.plist")):
        raise SupervisorError(f"{arguments.directory} is not an iOS backup. Select the folder DIRECTORY/UDID.")
    show(arguments, {detail.name: detail.value for detail in details.backup(arguments.directory)})


async def backup_files(arguments: Arguments) -> None:
    text = arguments.search.casefold()
    with Backup.open(arguments.directory, backup_password(arguments.directory)) as backup:
        rows = [
            {"domain": domain, "path": path}
            for domain, path in backup.list_files(arguments.domain)
            if text in f"{domain}/{path}".casefold()
        ]
        show(arguments, rows, empty="No files.")


async def backup_restore(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        require_confirmation(arguments, lockdown.udid)
        source = arguments.source or str(lockdown.udid)
        password = backup_password(arguments.directory / source)
        with progress_line(stats=arguments.stats) as progress:
            await backups.restore(lockdown, arguments.directory, source, password, progress=progress)
    note("Restore complete. The device restarts.")


async def backup_restore_app(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        require_confirmation(arguments, lockdown.udid)
        source = arguments.source or str(lockdown.udid)
        password = backup_password(arguments.directory / source)
        app = arguments.identifier
        with progress_line(stats=arguments.stats) as progress:
            await backups.restore_app(lockdown, arguments.directory, source, password, app, progress=progress)
    note("Restore complete. The device restarts.")


async def backup_encryption(arguments: Arguments) -> None:
    if arguments.action == "status":
        async with device.connect(arguments.udid, host=arguments.host) as lockdown:
            show(arguments, {"encrypted": await backups.will_encrypt(lockdown)})
        return
    if arguments.action == "enable":
        new = ask_password("New backup password")
        if not new or new != ask_password("Repeat the password"):
            raise SupervisorError("The passwords are empty or do not match.")
        old = ""
    else:
        old, new = ask_password("Current backup password"), ""
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        await backups.change_password(lockdown, old, new)


def extract_files(backup: Backup, names: list[str], destination: Path, *, replace: bool) -> None:
    if not replace:
        backup.refuse_existing(destination, [(domain, path) for domain, _, path in (n.partition("/") for n in names)])
    copied, missing, damaged = exports.copy_files(backup, names, destination)
    note(f"Extracted {count_files(copied)}.")
    if missing or damaged:
        problems = f"{count_files(missing)} not in the backup, {count_files(len(damaged))} damaged"
        raise SupervisorError(f"Not all the files could be extracted: {problems}.")


async def backup_extract(arguments: Arguments) -> None:
    with Backup.open(arguments.directory, backup_password(arguments.directory)) as backup:
        if arguments.file:
            extract_files(backup, arguments.file, arguments.destination, replace=arguments.force)
            return
        arguments.destination.mkdir(parents=True, exist_ok=True, mode=0o700)
        number = backup.extract(arguments.destination, arguments.domain, replace=arguments.force)
        note(f"Extracted {count_files(number)}.")


async def backup_list(arguments: Arguments) -> None:
    show(
        arguments,
        [dataclasses.asdict(backup) for backup in backups.find(arguments.directory)],
        empty="No backups in this folder.",
    )


async def export(arguments: Arguments) -> None:
    formats.require_format(arguments.kind, arguments.output.suffix)
    password = backup_password(arguments.directory)
    result = exports.export(
        arguments.directory,
        password,
        arguments.kind,
        arguments.output,
        arguments.files,
        selection=exports.Selection(arguments.chat, arguments.first, arguments.last),
        replace=arguments.force,
    )
    note(f"Exported {result.records} records.")
    if arguments.files is not None:
        note(f"Copied {count_files(result.copied)}.")
    if result.missing:
        note(f"{count_files(result.missing)} {'is' if result.missing == 1 else 'are'} not in the backup.")
    for name in result.damaged:
        note(f"Damaged: {name}")
    if result.damaged and not result.copied:
        raise SupervisorError("None of the files could be read. The backup is damaged.")


def read_records(arguments: Arguments, text: str = "") -> list[dict[str, Any]]:
    selection = exports.Selection(arguments.chat, arguments.first, arguments.last)
    password = backup_password(arguments.directory)
    return exports.find(arguments.directory, password, arguments.kind, selection, text)


async def show_records(arguments: Arguments) -> None:
    found = read_records(arguments, arguments.search)
    if arguments.json:
        found = [json.loads(json.dumps(record, default=formats.text_of)) for record in found]
    else:
        found = [{key: formats.text_of(value) for key, value in record.items()} for record in found]
    show(arguments, found, empty="No records match.", shorten=True)


async def show_chats(arguments: Arguments) -> None:
    chats = exports.chats(read_records(arguments))
    show(arguments, [{"chat": name, "messages": number} for name, number in chats.items()], empty="No chats.")


async def contacts_pictures(arguments: Arguments) -> None:
    password = backup_password(arguments.directory)
    number = exports.save_contact_pictures(arguments.directory, password, arguments.destination)
    note(f"Saved {count_files(number)}.")


# A new device, and a new iOS


def show_checks(arguments: Arguments, found: list[checks.Check]) -> None:
    show(arguments, [{"state": check.state.value, "text": check.text} for check in found])
    if checks.failures(found):
        raise SupervisorError("The device did not pass all the checks.")


async def move_check(arguments: Arguments) -> None:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        found = await move.check(lockdown, arguments.backup)
    show_checks(arguments, found)
    note("The device passes the checks.")


async def move_restore(arguments: Arguments) -> None:
    note(EXPERIMENTAL)
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        require_confirmation(arguments, lockdown.udid)
        password = backup_password(arguments.backup)
        with progress_line(stats=arguments.stats) as progress:
            await move.restore(lockdown, arguments.backup, password, progress=progress)
    note("Restore complete. The device restarts. Keep the old device until you have checked the new one.")


async def chosen_target(arguments: Arguments) -> tuple[device.Target, dict[str, Any]]:
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        return device.Target(str(lockdown.udid), arguments.host), lockdown.all_values


async def find_firmware(values: dict[str, Any]) -> ios_update.Firmware | None:
    firmware = await asyncio.to_thread(ios_update.find, values["ProductType"], values["ProductVersion"])
    if firmware is None:
        note("The device already has the newest iOS.")
    return firmware


async def update_check(arguments: Arguments) -> None:
    target, _ = await chosen_target(arguments)
    firmware, found = await ios_update.look(target, arguments.directory)
    if firmware is None:
        note("The device already has the newest iOS.")
        return
    present = "downloaded" if (ios_update.cache() / firmware.name).is_file() else "not downloaded"
    note(f"iOS {firmware.version} ({firmware.build}), {firmware.size / 1e9:.1f} GB, {present}.")
    note(f"File {firmware.name}, SHA-256 {firmware.sha256}")
    show_checks(arguments, found)
    note("The device passes the checks.")


async def update_download(arguments: Arguments) -> None:
    _, values = await chosen_target(arguments)
    if firmware := await find_firmware(values):
        with progress_line(stats=arguments.stats) as progress:
            path = await ios_update.download(firmware, ios_update.cache(), progress)
        note(f"Download complete: {path}")


async def update_install(arguments: Arguments) -> None:
    note(EXPERIMENTAL)
    target, values = await chosen_target(arguments)
    require_confirmation(arguments, target.udid)
    firmware = await find_firmware(values)
    if firmware is None:
        return
    note("Checking the device and the file.")
    path = await ios_update.prepare(target, firmware, arguments.directory)
    note("The installation starts. You cannot stop it. Do not disconnect the device.")
    # Half an installation leaves a device that does not start, also if the user closes the terminal.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if sys.platform != "win32":
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    with progress_line(stats=arguments.stats) as progress:
        await ios_update.install(target.udid, path, ios_update.cache() / "update.log", note, progress)
    path.unlink()  # it has more than 10 GB
    note("The update is complete. The device restarts, and can ask for its passcode.")


async def update_leave_recovery(arguments: Arguments) -> None:
    del arguments
    await ios_update.leave_recovery(ios_update.cache() / "update.log")
    note("The device restarts and leaves the recovery mode.")


# Commands that make sense on several devices. A command that needs --confirm, or that writes to one file, does not.
FOR_ALL_DEVICES = (
    apps_install,
    apps_uninstall,
    backup_create,
    blueprint_apply,
    contacts_add,
    home_screen_restore,
    pair,
    power,
    profile_install,
    profile_remove,
    provisioning_install,
    provisioning_remove,
    supervise,
    wallpaper,
    wifi,
)


async def run_on_all_devices(arguments: Arguments) -> int:
    """Run the command on one attached device after the other. A problem with one does not stop the others."""
    if arguments.udid or arguments.host:
        raise SupervisorError("Use --all-devices without --udid and --host.")
    if arguments.run not in FOR_ALL_DEVICES:
        raise SupervisorError("This command does not work with --all-devices. Run it for one device with --udid.")
    udids = await device.attached_udids()
    if not udids:
        raise SupervisorError(NO_DEVICE)
    failed: list[str] = []
    for udid in udids:
        note(f"Device {udid}:")
        arguments.udid = udid
        try:
            await arguments.run(arguments)
        except REPORTED as error:
            note(f"error: {describe(error)}")
            failed.append(udid)
    if failed:
        note(f"{len(failed)} of {len(udids)} devices failed: {', '.join(failed)}")
    return 1 if failed else 0


async def keep_awake(arguments: Arguments, run: Callable[[Arguments], Awaitable[int | None]]) -> int | None:
    """Keep the device awake, and give its connection to the command, because iOS dislikes a second one."""
    if arguments.all_devices:
        raise SupervisorError("Use --stay-awake without --all-devices.")
    async with device.connect(arguments.udid, host=arguments.host) as lockdown:
        arguments.udid = str(lockdown.udid)
        if isinstance(lockdown, TcpLockdownClient):
            arguments.host = lockdown.hostname
        with device.shared(arguments.udid, lockdown):
            return await run_beside(lockdown, run(arguments))


async def run_beside(lockdown: LockdownClient, work: Awaitable[int | None]) -> int | None:
    awake = asyncio.create_task(automatic.stay_awake(lockdown))
    try:
        return await work
    finally:
        awake.cancel()
        await asyncio.gather(awake, return_exceptions=True)


async def start(arguments: Arguments) -> int | None:
    run = run_on_all_devices if arguments.all_devices else arguments.run
    begin = time.monotonic()
    try:
        return await (keep_awake(arguments, run) if arguments.stay_awake else run(arguments))
    finally:
        if arguments.stats:
            seconds, moved = time.monotonic() - begin, traffic.total.bytes
            speed = moved / max(seconds, 0.001) / 1e6
            note(f"Moved {traffic.amount(moved)} in {traffic.duration(seconds)}, {speed:.1f} MB/s.")


def count_files(number: int) -> str:
    return f"{number} file" if number == 1 else f"{number} files"


def add(group: Any, name: str, run: Any, summary: str) -> argparse.ArgumentParser:
    command = group.add_parser(name, help=summary, description=summary)
    command.set_defaults(run=run)
    return command


def add_group(commands: Any, name: str, summary: str) -> Any:
    return commands.add_parser(name, help=summary).add_subparsers(required=True, metavar="COMMAND")


def add_device_commands(commands: Any) -> None:
    command = add(commands, "devices", devices, "list the attached devices")
    command.add_argument("--known", action="store_true", help="list the devices that the desktop app knows, by name")
    add(commands, "info", info, "show the device's model and iOS version")
    add(commands, "storage", storage, "show the space that photos, apps and other data use")
    command = add(commands, "details", show_all_details, "show all the technical information of the device")
    command.add_argument("--private", action="store_true", help="also show the serial numbers and other private values")
    command = add(commands, "connection", connection, "show the type and the response time of the connection")
    command.add_argument("--watch", action="store_true", help="continue until Ctrl+C, and count lost connections")

    group = add_group(commands, "settings", "show and change what the desktop app remembers")
    add(group, "show", settings_show, "show the settings of the app")
    command = add(group, "set", settings_set, "change the settings while the app is closed")
    command.add_argument("--backup-folder", type=Path, metavar="DIRECTORY")
    command.add_argument("--keep-awake", choices=["on", "off"], help="keep a device on Wi-Fi awake")
    command.add_argument("--nerd-stats", choices=["on", "off"], help="show the technical information")

    command = add(commands, "pair", pair, "pair with the device")
    command.add_argument("--identity", help="pair without a prompt on a device this identity supervises")
    command = add(commands, "wifi", wifi, "allow connections without a cable, on the same network")
    command.add_argument("action", choices=["on", "off", "status"])
    add(commands, "status", status, "show whether the device is supervised, and by whom")
    command = add(commands, "supervise", supervise, "supervise an erased device")
    command.add_argument("--identity", required=True)
    command.add_argument("--activate", action="store_true", help="activate the device with Apple first if needed")
    command = add(commands, "erase", erase, "erase all content and settings")
    command.add_argument("--confirm", required=True, metavar="UDID", help="the UDID of the device to erase")


def add_profile_commands(commands: Any) -> None:
    group = add_group(commands, "identity", "manage supervision identities")
    command = add(group, "create", identity_create, "create an identity")
    command.add_argument("name")
    command.add_argument("--organization", required=True, help="the name the device shows as its supervisor")
    add(group, "list", identity_list, "list the identities")
    add(group, "show", identity_show, "show the certificate of an identity").add_argument("name")

    group = add_group(commands, "profile", "build, install and remove configuration profiles")
    add(group, "list", profile_list, "list the installed profiles")
    command = add(group, "install", profile_install, "install a .mobileconfig file")
    command.add_argument("file", type=Path)
    command.add_argument("--identity", help="install without a prompt")
    command = add(group, "remove", profile_remove, "remove a profile")
    command.add_argument("identifier")
    command.add_argument("--identity")
    command = add(group, "restrictions", profile_restrictions, "build a restrictions profile")
    command.add_argument("--deny", action="append", default=[], metavar="KEY", help="an allow* key to switch off")
    command.add_argument("--force", action="append", default=[], metavar="KEY", help="a force* key to switch on")
    command.add_argument("--output", type=Path, required=True)
    command.add_argument("--replace", action="store_true", help=REPLACE)
    add(group, "restriction-keys", profile_restriction_keys, "list the restriction keys")
    command = add(group, "kiosk", profile_kiosk, "build a profile that locks the device to one app")
    command.add_argument("bundle_identifier")
    command.add_argument("--output", type=Path, required=True)
    command.add_argument("--force", action="store_true", help=REPLACE)

    command = add(group, "wifi", profile_wifi, "build a profile for a Wi-Fi network")
    command.add_argument("ssid")
    command.add_argument("--hidden", action="store_true", help="the network does not show its name")
    command.add_argument("--output", type=Path, required=True)

    command = add(group, "create", profile_create, "create an empty profile, to fill with 'add'")
    command.add_argument("file", type=Path)
    command.add_argument("name", help="the name that the device shows")
    command = add(group, "kinds", profile_kinds, "list the kinds of settings, or the fields of one kind")
    command.add_argument("kind", nargs="?", help="a kind, or 'general' for the profile itself")
    command = add(group, "show", profile_show, "show the settings in a profile, without the passwords")
    command.add_argument("file", type=Path)
    changes_help = "KEY=VALUE, KEY= to remove a value, or only the KEY of a password"
    raw_help = "first replace all these settings with the dictionary in a property list file"
    command = add(group, "add", profile_add, "add settings to a profile")
    command.add_argument("file", type=Path)
    command.add_argument("kind", help="a kind from 'kinds', or any payload type of Apple")
    command.add_argument("changes", nargs="*", metavar="CHANGE", help=changes_help)
    command.add_argument("--raw", type=Path, metavar="PLIST", help=raw_help)
    command = add(group, "edit", profile_edit, "change settings in a profile")
    command.add_argument("file", type=Path)
    command.add_argument("number", type=int, help="the number from 'show'")
    command.add_argument("changes", nargs="*", metavar="CHANGE", help=changes_help)
    command.add_argument("--raw", type=Path, metavar="PLIST", help=raw_help)
    command = add(group, "sign", profile_sign, "write a signed copy of a profile")
    command.add_argument("file", type=Path)
    command.add_argument("output", type=Path)
    signer = command.add_mutually_exclusive_group(required=True)
    signer.add_argument("--identity", help="a supervision identity")
    signer.add_argument("--certificate", type=Path, metavar="FILE", help="your certificate: .p12, .pfx, .pem or .cer")
    command.add_argument("--key", type=Path, metavar="FILE", help="the private key, if the certificate file has none")
    command = add(group, "unsign", profile_unsign, "write a copy of a signed profile without the signature")
    command.add_argument("file", type=Path)
    command.add_argument("output", type=Path)
    command = add(group, "import", profile_import, "add settings from another profile, a property list or JSON")
    command.add_argument("file", type=Path)
    command.add_argument("source", type=Path)
    command.add_argument("numbers", type=int, nargs="*", help="only these settings of the other profile, from 'show'")
    command.add_argument("--kind", default="", help="what the values are, if the file does not say it")
    command = add(group, "export", profile_export, "write one group of settings to a .plist or .json file")
    command.add_argument("file", type=Path)
    command.add_argument("number", type=int, help="the number from 'show'")
    command.add_argument("output", type=Path)
    command = add(group, "duplicate", profile_duplicate, "copy one group of settings in a profile")
    command.add_argument("file", type=Path)
    command.add_argument("number", type=int, help="the number from 'show'")
    command = add(group, "renew", profile_renew, "give a copied profile its own identifiers")
    command.add_argument("file", type=Path)
    command = add(
        group, "check", profile_check, "find missing values, and settings that a version of iOS does not have"
    )
    command.add_argument("file", type=Path)
    command.add_argument("--from-ios", default="", metavar="VERSION", help="the oldest version of your devices")
    command.add_argument("--to-ios", default="", metavar="VERSION", help="the newest version of your devices")
    command = add(group, "search", profile_search_settings, "find settings by name, also those not in the profile")
    command.add_argument("file", type=Path)
    command.add_argument("text")
    command = add(group, "raise", profile_raise, "move an entry of a list one place up")
    command.add_argument("file", type=Path)
    command.add_argument("number", type=int, help="the number from 'show'")
    command.add_argument("key", help="the key of the entry, for example Pages.1")
    command = add(group, "drop", profile_drop, "remove settings from a profile")
    command.add_argument("file", type=Path)
    command.add_argument("number", type=int, help="the number from 'show'")

    group = add_group(
        commands, "blueprint", "keep a set of profiles, apps, a wallpaper and a home screen, and apply it to devices"
    )
    add(group, "list", blueprint_list, "list the blueprints")
    add(group, "create", blueprint_create, "create an empty blueprint").add_argument("name")
    add(group, "show", blueprint_show, "list the files in a blueprint").add_argument("name")
    command = add(group, "add", blueprint_add, "copy files into a blueprint")
    command.add_argument("name")
    files_help = "profiles (.mobileconfig), apps (.ipa), a wallpaper (.png, .jpg) or a home screen layout (.plist)"
    command.add_argument("files", nargs="+", type=Path, metavar="FILE", help=files_help)
    command = add(group, "add-home-screen", blueprint_add_home_screen, "copy the home screen of the device into it")
    command.add_argument("name")
    command = add(group, "remove", blueprint_remove, "remove a file from a blueprint")
    command.add_argument("name")
    command.add_argument("item", help="the name of the file, from 'show'")
    add(group, "delete", blueprint_delete, "delete a blueprint and the files in it").add_argument("name")
    command = add(group, "apply", blueprint_apply, "apply a blueprint to the device")
    command.add_argument("name")
    command.add_argument("--identity", help="needed for a wallpaper, and to install profiles without a prompt")

    group = add_group(commands, "provisioning", "manage the provisioning profiles of apps that you sign")
    add(group, "list", provisioning_list, "list the provisioning profiles")
    add(group, "install", provisioning_install, "install a .mobileprovision file").add_argument("file", type=Path)
    add(group, "remove", provisioning_remove, "remove a provisioning profile").add_argument("uuid")


def add_supervised_commands(commands: Any) -> None:
    command = add(commands, "wallpaper", wallpaper, "set the wallpaper of a supervised device")
    command.add_argument("file", type=Path, help="a PNG or JPEG file")
    command.add_argument("--identity", required=True)
    command.add_argument("--screen", choices=["lock", "home", "both"], default="both")

    group = add_group(commands, "passcode", "remove a forgotten passcode from a supervised device")
    command = add(group, "save-token", passcode_save_token, "save an unlock token, while the device has no passcode")
    command.add_argument("--identity", required=True)
    command = add(group, "clear", passcode_clear, "remove the passcode with the saved token")
    command.add_argument("--identity", required=True)
    command.add_argument("--confirm", required=True, metavar="UDID", help="the UDID of the device to unlock")


def add_app_commands(commands: Any) -> None:
    group = add_group(commands, "store", "get apps from the App Store with ipatool")
    add(group, "search", store_search, "search for apps").add_argument("term")
    command = add(group, "download", store_download, "download an app as an .ipa file")
    command.add_argument("identifier", help="the bundle identifier")
    command.add_argument("file", type=Path)
    command.add_argument("--purchase", action="store_true", help="first add the free app to your Apple Account")
    command = add(group, "install", store_install, "download an app and install it")
    command.add_argument("identifier", help="the bundle identifier")
    command.add_argument("--purchase", action="store_true", help="first add the free app to your Apple Account")

    group = add_group(commands, "apps", "manage apps")
    command = add(group, "list", apps_list, "list the apps")
    command.add_argument("--system", action="store_true", help="include Apple's")
    command.add_argument("--details", action="store_true", help="also show the build, the needed iOS and the sizes")
    command = add(group, "icon", apps_icon, "save the icon of an app as PNG")
    command.add_argument("identifier")
    command.add_argument("file", type=Path)
    add(group, "install", apps_install, "install a signed .ipa file").add_argument("file", type=Path)
    add(group, "uninstall", apps_uninstall, "remove an app and its data").add_argument("identifier")


def add_tool_commands(commands: Any) -> None:
    command = add(commands, "battery", battery, "show the battery level and health")
    command.add_argument("--watch", action="store_true", help="show the live power until you press Ctrl+C")
    for name, action, summary in (
        ("restart", "Restart", "restart the device"),
        ("shutdown", "Shutdown", "switch the device off"),
        ("sleep", "Sleep", "switch the screen off"),
    ):
        add(commands, name, power, summary).set_defaults(action=action)
    add(commands, "rename", rename, "change the name of the device").add_argument("name")
    command = add(commands, "log", log, "show the live log of the device until you press Ctrl+C")
    command.add_argument("--match", default="", metavar="TEXT", help="show only the lines with this text")

    group = add_group(commands, "screen", "save a picture of the screen")
    add(group, "prepare", screen_prepare, "put Apple's disk image for developers on the device")
    add(group, "save", screen_save, "save the screen, usually as PNG").add_argument("file", type=Path)

    command = add(group, "watch", screen_watch, "replace a picture of the screen again and again until Ctrl+C")
    command.add_argument("file", type=Path)
    command.add_argument("--every", type=positive_seconds, default=1.0, metavar="SECONDS")
    add(group, "lock-screen", screen_lock_screen, "save the lock screen as PNG").add_argument("file", type=Path)

    group = add_group(commands, "crashes", "copy crash reports")
    command = add(group, "pull", crashes_pull, "copy the crash reports")
    command.add_argument("destination", type=Path)
    command.add_argument("--force", action="store_true", help=REPLACE)

    group = add_group(commands, "home-screen", "save and restore the layout of the home screen")
    command = add(group, "save", home_screen_save, "write the layout to a file")
    command.add_argument("file", type=Path)
    command.add_argument("--force", action="store_true", help=REPLACE)
    add(group, "restore", home_screen_restore, "apply a saved layout").add_argument("file", type=Path)


def add_file_commands(commands: Any) -> None:
    group = add_group(commands, "files", "manage files in the device's media folder, or in an app")
    command = add(group, "ls", files_ls, "list a folder")
    command.add_argument("path", nargs="?", default="/")
    command.add_argument("--long", action="store_true", help="also show the size and the last change")
    add(group, "mkdir", files_mkdir, "make a folder").add_argument("path")
    command = add(group, "rename", files_rename, "change the name of a file or folder")
    command.add_argument("path")
    command.add_argument("name")
    command = add(group, "pull", files_pull, "copy from the device")
    command.add_argument("source")
    command.add_argument("destination", type=Path)
    command.add_argument("--force", action="store_true", help=REPLACE)
    command = add(group, "push", files_push, "copy to the device")
    command.add_argument("source", type=Path)
    command.add_argument("destination")
    command.add_argument("--force", action="store_true", help="replace files that exist on the device")
    add(group, "rm", files_rm, "delete a file or folder").add_argument("path")
    for command in group.choices.values():
        command.add_argument("--app", metavar="BUNDLE_ID", help="use the documents of this app")

    group = add_group(commands, "photos", "list and copy photos")
    command = add(group, "list", photos_list, "list the photos, the newest first")
    add_photo_choice(command)
    command.add_argument("--formats", action="store_true", help="only count the files and bytes of each format")
    command = add(group, "copy", photos_copy, "copy photos into one folder, and leave out those already there")
    command.add_argument("destination", type=Path)
    add_photo_choice(command)
    command = add(group, "show", photos_show, "save one photo as a picture that any program opens")
    command.add_argument("name", help="the name or the path from 'list'")
    command.add_argument("file", type=Path)
    command = add(group, "pull", photos_pull, "copy the camera roll")
    command.add_argument("destination", type=Path)
    add_days(command)
    command.add_argument("--force", action="store_true", help=REPLACE)

    group = add_group(commands, "music", "copy music")
    add(group, "pull", music_pull, "copy the songs, sorted by artist").add_argument("destination", type=Path)


def add_backup_commands(commands: Any) -> None:
    group = add_group(commands, "backup", "make, restore and read backups")
    command = add(group, "create", backup_create, "back up the device into DIRECTORY/UDID")
    command.add_argument("directory", type=Path)
    command.add_argument("--full", action="store_true", help="do not build on the previous backup")
    command.add_argument("--keep", type=positive_number, metavar="NUMBER", help="keep this number of older versions")
    command.add_argument("--scheduled", action="store_true", help="show a notification and save the result")
    command = add(group, "schedule", backup_schedule, "make backups automatically with a systemd timer")
    command.add_argument("directory", type=Path)
    command.add_argument("--every", default="daily", metavar="TIME", help="hourly, daily, weekly or 'Mon *-*-* 20:00'")
    command.add_argument("--keep", type=positive_number, metavar="NUMBER", help="keep this number of older versions")
    add(group, "status", backup_status, "show the schedule and the last automatic backup")
    command = add(group, "info", backup_info, "show the format, the size and the state of the backup in DIRECTORY/UDID")
    command.add_argument("directory", type=Path)
    add(group, "unschedule", backup_unschedule, "stop the automatic backups")
    command = add(group, "files", backup_files, "list the files in a backup")
    command.add_argument("directory", type=Path)
    command.add_argument("--domain", help="only this domain, for example CameraRollDomain")
    command.add_argument("--search", default="", metavar="TEXT", help="only the files with this text in the name")
    command = add(group, "restore", backup_restore, "restore DIRECTORY/UDID to the device")
    command.add_argument("directory", type=Path)
    command.add_argument("--source", metavar="UDID", help="restore the backup of another device")
    command.add_argument("--confirm", required=True, metavar="UDID", help="the UDID of the device to overwrite")
    command = add(group, "restore-app", backup_restore_app, "restore only the data of one app")
    command.add_argument("directory", type=Path)
    command.add_argument("identifier", help="the bundle identifier of an installed app")
    command.add_argument("--source", metavar="UDID", help="use the backup of another device")
    command.add_argument("--confirm", required=True, metavar="UDID", help="the UDID of the device to change")
    command = add(group, "encryption", backup_encryption, "switch backup encryption on or off, or show it")
    command.add_argument("action", choices=["enable", "disable", "status"])
    add(group, "list", backup_list, "list the backups in DIRECTORY").add_argument("directory", type=Path)
    command = add(group, "extract", backup_extract, "extract files from a backup")
    command.add_argument("directory", type=Path)
    command.add_argument("destination", type=Path)
    which = command.add_mutually_exclusive_group()
    which.add_argument("--domain", help="only this domain, for example CameraRollDomain")
    which.add_argument("--file", action="append", metavar="DOMAIN/PATH", help="only this file, one or more times")
    command.add_argument("--force", action="store_true", help=REPLACE)


def add_change_commands(commands: Any) -> None:
    group = add_group(commands, "move", "restore the backup of an old device to a new one (experimental)")
    command = add(group, "check", move_check, "check if the attached device can take the backup")
    command.add_argument("backup", type=Path, metavar="DIRECTORY/UDID")
    command = add(group, "restore", move_restore, "check again, then restore the backup to the attached device")
    command.add_argument("backup", type=Path, metavar="DIRECTORY/UDID")
    command.add_argument("--confirm", required=True, metavar="UDID", help="the UDID of the new device")

    group = add_group(commands, "update", "update iOS and keep the data (experimental)")
    command = add(group, "check", update_check, "look for a newer iOS, and check the device and its backup")
    command.add_argument("directory", type=Path, help="the folder of the backups")
    add(group, "download", update_download, "download the newest iOS for the device from Apple")
    command = add(group, "install", update_install, "install the downloaded iOS")
    command.add_argument("directory", type=Path, help="the folder of the backups")
    command.add_argument("--confirm", required=True, metavar="UDID", help="the UDID of the device to update")
    add(group, "leave-recovery", update_leave_recovery, "restart a device that shows a cable and a computer")


def add_record_commands(commands: Any) -> None:
    for name in exports.READERS:
        group = add_group(
            commands, name, "export and add contacts" if name == "contacts" else f"export {RECORDS[name]}"
        )
        command = add(group, "export", export, f"export {RECORDS[name]} from a backup")
        add_record_choice(command, name)
        choices = ", ".join(formats.suffixes(name))
        command.add_argument("output", type=Path, help=f"the suffix selects the format: {choices}")
        command.add_argument("--files", type=Path, metavar="FOLDER", help="also copy the attached files to FOLDER")
        command.add_argument("--force", action="store_true", help=REPLACE)
        command = add(group, "show", show_records, f"show {RECORDS[name]} in a backup")
        add_record_choice(command, name)
        command.add_argument("--search", default="", metavar="TEXT", help="only the records with this text")
        if name in exports.WITH_CHATS:
            add_record_choice(add(group, "chats", show_chats, "list the chats, the newest first"), name)
        if name == "contacts":
            command = add(group, "pictures", contacts_pictures, "save the pictures of the contacts in a backup")
            command.add_argument("directory", type=Path)
            command.add_argument("destination", type=Path)
            command = add(group, "add", contacts_add, "add the contacts of a vCard file to the device")
            command.add_argument("file", type=Path)
            command = add(group, "save", contacts_save, "save the contacts on the device, without a backup")
            command.add_argument("file", type=Path, help="the suffix selects the format")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="idevice-configurator", description="Supervise and manage iPhones and iPads.")
    parser.add_argument("--udid", help="the device to use, needed when several are attached")
    parser.add_argument("--host", metavar="ADDRESS", help="connect to this address on the network instead of by USB")
    parser.add_argument("--all-devices", action="store_true", help="run the command on each attached device")
    parser.add_argument("--json", action="store_true", help="print results as JSON")
    parser.add_argument("--stay-awake", action="store_true", help="keep the device awake while the command runs")
    parser.add_argument("--stats", action="store_true", help="show the time and the speed at the end")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    add_device_commands(commands)
    add_profile_commands(commands)
    add_supervised_commands(commands)
    add_app_commands(commands)
    add_tool_commands(commands)
    add_file_commands(commands)
    add_backup_commands(commands)
    add_change_commands(commands)
    add_record_commands(commands)
    return parser


def use_utf_8() -> None:
    """Windows gives a pipe or a file an old encoding, which lacks most characters. A console has its own way."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def is_closed_pipe(error: OSError) -> bool:
    """The program that reads the output stopped. Windows reports this as a wrong argument."""
    return isinstance(error, BrokenPipeError) or (sys.platform == "win32" and error.errno == errno.EINVAL)


def drop_output() -> None:
    """Try to write the rest of the output. If that fails, drop it, or Python would complain about it at its end."""
    try:
        sys.stdout.flush()
    except OSError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main(argv: Sequence[str] | None = None) -> int:
    open_closed_streams()
    if sys.platform == "win32":
        use_utf_8()
    arguments = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        for notice in former_name.move():
            note(notice)
        status = asyncio.run(start(arguments)) or 0
        say("", end="", flush=True)
        return status
    except KeyboardInterrupt:
        status = 130  # the usual status of a command that Ctrl+C ended
    except OutputError as error:
        status = 1
        if is_closed_pipe(error.reason):
            status = 141  # the usual status if the reader stops early, for example `head`
        else:
            note(f"error: {describe(error.reason)}")
    except REPORTED as error:
        status = 1
        note(f"error: {describe(error)}")
    drop_output()
    return status

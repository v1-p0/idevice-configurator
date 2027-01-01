# ABOUTME: The state of the profile editor: the parts of one profile, and rows for the fields of the selected part.
# ABOUTME: It works on a copy. The file changes only when the user saves.
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from idevice_configurator import categories, editor, exports, payloads, profile_search
from idevice_configurator.errors import REPORTED, SupervisorError, describe
from idevice_configurator.gui.controller import Controller, new_export
from idevice_configurator.payloads import FILES, Field, Kind

CHOICE_NAMES = {
    "EmailTypeIMAP": "IMAP",
    "EmailTypePOP": "POP",
    13: "TLS (13)",
    17: "LEAP (17)",
    18: "EAP-SIM (18)",
    21: "TTLS (21)",
    23: "EAP-AKA (23)",
    25: "PEAP (25)",
    43: "EAP-FAST (43)",
}

OTHER_KEYS = "Other keys"
OTHER_KEYS_TEXT = "Apple's schema does not have these keys. The editor keeps them."
DETAILS_TEXT = "Optional labels. The editor already made an identifier."


def choice_name(choice: Any) -> str:
    return CHOICE_NAMES.get(choice, str(choice).removeprefix("EmailAuth"))


def section_path(name: str) -> str:
    """The path of the row for a section. No key of Apple has a colon, so it is never the path of a field."""
    return f"section:{name}"


class ProfileEditor(QObject):
    # Separate, because new rows replace the controls, and the user can be typing in one of them.
    changed = Signal()
    rowsChanged = Signal()
    candidatesChanged = Signal()
    resultsChanged = Signal()
    # The user went to a part, and to the field with this path if it is not empty.
    selected = Signal(str)
    opened = Signal()
    saved = Signal()

    def __init__(self, controller: Controller) -> None:
        super().__init__(controller)
        self._controller = controller
        self._profile = editor.Profile.create("Profile")
        self._path = Path()
        self._part = 0
        self._rows: list[dict[str, Any]] = []
        self._results: list[profile_search.Result] = []
        self._only_set = False
        # The sections, groups and entries that are open, by their paths.
        self._open: set[str] = set()
        # Those that the user closed while only the fields with a value show. There, all are open at first.
        self._closed: set[str] = set()
        # Texts that are not valid yet, and the reasons, for each part and field.
        self._rejected: dict[tuple[int, str], tuple[str, str]] = {}
        # The result of the last action. The dialog covers the messages of the window.
        self._notice = ""
        # What the user must know about the file while it is open.
        self._warning = ""
        # The settings in the files that the user imports, until the user chooses some of them.
        self._candidates: list[dict[str, Any]] = []
        # The oldest and the newest version of iOS to check for.
        self._versions = ("", "")

    parts = Property(list, lambda self: [asdict(part) for part in self._profile.parts()], notify=changed)
    part = Property(int, lambda self: self._part, notify=changed)
    kind = Property(str, lambda self: self._profile.parts()[self._part].kind, notify=changed)
    explanation = Property(str, lambda self: self._explanation(), notify=changed)
    problems = Property(str, lambda self: "\n".join(self._problems()), notify=changed)
    valid = Property(bool, lambda self: not self._rejected, notify=changed)
    candidates = Property(
        list,
        lambda self: [asdict(part) for part in editor.describe_settings(self._candidates)],
        notify=candidatesChanged,
    )
    rows = Property(list, lambda self: self._rows, notify=rowsChanged)
    # QML cannot read a Python dict, but PySide also takes the name of a Qt type. Its type hints do not say so.
    onlySet = Property(bool, lambda self: self._only_set, notify=selected)
    counts = Property("QVariantMap", lambda self: self._counts(), notify=changed)  # pyright: ignore[reportArgumentType]
    results = Property(list, lambda self: [asdict(result) for result in self._results], notify=resultsChanged)
    kinds = Property(
        list,
        lambda self: [
            {
                "kind": name,
                "label": payloads.kinds()[name].label,
                "text": f"{payloads.notes(payloads.kinds()[name])} {payloads.kinds()[name].text}".strip(),
                "group": group,
            }
            for group, names in categories.GROUPS.items()
            for name in names
        ],
        constant=True,
    )

    def _explanation(self) -> str:
        kind = self._profile.kind(self._part)
        if kind is None:
            return "The tool does not know the fields of these settings. Edit them as a property list."
        return f"{payloads.notes(kind)} {kind.text}".strip() if self._part else ""

    def _problems(self) -> list[str]:
        """First the wrong values, because the user cannot save them, and they can be in another part."""
        parts = self._profile.parts()
        wrong = [
            f"{parts[number].title if number else 'General'}: {reason}"
            for (number, _), (_, reason) in self._rejected.items()
        ]
        try:
            unsupported = self._profile.unsupported(*self._versions)
        except SupervisorError as error:
            unsupported = [describe(error)]
        texts = [text for text in (self._warning, self._notice) if text]
        return [*texts, *wrong, *unsupported, *self._profile.problems()]

    def open(self, profile: editor.Profile, path: Path, warning: str = "") -> None:
        self._profile, self._path, self._warning = profile, path, warning
        self._rejected, self._notice, self._only_set = {}, "", False
        self.selectPart(0)
        self.opened.emit()

    # Rows

    def _show_rows(self) -> None:
        kind = self._profile.kind(self._part)
        self._rows = list(self._rows_of_kind(kind)) if kind else []
        self.rowsChanged.emit()
        self.changed.emit()

    def _rows_of_kind(self, kind: Kind) -> Iterator[dict[str, Any]]:
        for section, fields in categories.sections(kind).items():
            # Each payload has a name and an identifier, so these are not settings that the user looks for.
            if section == categories.DETAILS and self._only_set and self._part:
                continue
            path = section_path(section)
            is_open = not section or self._is_open(path)
            level = 1 if section else 0
            inside = [row for field in fields for row in self._rows_of(field, field.key, level)]
            if section and (inside or not self._only_set):
                text = DETAILS_TEXT if section == categories.DETAILS else ""
                yield self._heading(path, section, text, is_open)
            if is_open:
                yield from inside
        if unknown := self._unknown():
            path = section_path(OTHER_KEYS)
            yield self._heading(path, OTHER_KEYS, OTHER_KEYS_TEXT, self._is_open(path))
            for key, value in unknown.items() if self._is_open(path) else ():
                yield {
                    "path": f"unknown:{key}",
                    "label": key,
                    "detail": f"Value: {value}",
                    "level": 1,
                    "number": 0,
                    "type": "unknown",
                }

    def _heading(self, path: str, label: str, detail: str, is_open: bool) -> dict[str, Any]:
        row = {"path": path, "label": label, "detail": detail, "level": 0, "number": 0}
        return row | {"type": "group", "open": is_open, "used": False, "list": False}

    def _is_open(self, path: str) -> bool:
        return path not in self._closed if self._only_set else path in self._open

    def _unknown(self) -> dict[str, Any]:
        """The keys that Apple's schema does not have, and their values without secrets."""
        kind = self._profile.kind(self._part)
        known = {field.key for field in kind.every} if kind else set[str]()
        return {key: value for key, value in self._profile.visible(self._part).items() if key not in known}

    def _counts(self) -> dict[str, int]:
        """The number of fields with a value in each section, by the path of its row."""
        kind = self._profile.kind(self._part)
        return {section_path(OTHER_KEYS): len(self._unknown())} | {
            section_path(section): sum(self._profile.value(self._part, field.key) is not None for field in fields)
            for section, fields in (categories.sections(kind).items() if kind else ())
            if section and section != categories.DETAILS
        }

    def _rows_of(self, field: Field, path: str, level: int, *, number: int = 0) -> Iterator[dict[str, Any]]:
        """The rows for a field and for the fields in it. `number` is the position in a list, from 1."""
        value = self._profile.value(self._part, path)
        if self._only_set and value is None and (self._part, path) not in self._rejected:
            return
        label = f"{field.label} {number}" if number else field.label
        row = {
            "path": path,
            "label": f"{label} (required)" if field.required and not number else label,
            "detail": " ".join(part for part in (payloads.notes(field), field.text) if part),
            "level": level,
            "number": number,
        }
        if not field.has_parts:
            yield row | self._control(field)
            return
        is_open = self._is_open(path)
        count = len(cast(list[Any], value)) if isinstance(value, list) else 0
        yield row | {"type": "group", "open": is_open, "used": value is not None, "list": field.item is not None}
        if not is_open:
            return
        for item in field.fields:
            yield from self._rows_of(item, f"{path}.{item.key}", level + 1)
        if field.item is not None:
            for index in range(count):
                yield from self._rows_of(field.item, f"{path}.{index}", level + 1, number=index + 1)

    def _control(self, field: Field) -> dict[str, Any]:
        item = field.item or field
        certificates = item.type == "reference"
        names = [*self._profile.certificates().values()] if certificates else [choice_name(c) for c in item.choices]
        hint = editor.describe_values(field) if field.type in ("number", "real") else ""
        if field.default is not None and field.type != "switch":
            hint = f"{hint} (without a value: {choice_name(field.default)})".strip()
        if field.type == "list":
            # An entry of a certificate or a choice is a check box. Other entries are lines of text.
            boxes = certificates or bool(names)
            return {"type": "options" if boxes else "lines", "hint": "One on each line", "choices": names}
        if certificates or names:
            first = "Not set" if field.default is None else f"Not set: {choice_name(field.default)}"
            return {"type": "choice", "choices": [first, *names], "hint": ""}
        if field.type in FILES:
            return {"type": "file", "choices": [], "hint": ""}
        control = "lines" if field.type in ("map", "plist") else field.type
        hints = {
            "map": "KEY=VALUE, one on each line",
            "plist": "A property list, for example <dict>…</dict>",
            "date": "For example 2027-01-31",
        }
        return {
            "type": control if control in ("lines", "password", "switch") else "text",
            "choices": [],
            "hint": hints.get(field.type, hint),
        }

    @Slot(int)
    def selectPart(self, number: int) -> None:
        self._select(number, "")

    def _select(self, number: int, path: str) -> None:
        self._part, self._closed = number, set()
        if path and self._profile.value(number, path) is None:
            self._only_set = False
        kind = self._profile.kind(number)
        # Open what the user must fill, and what has values.
        self._open = {
            field.key
            for field in (kind.fields if kind else ())
            if field.has_parts and (field.required or self._profile.value(number, field.key))
        }
        if kind and path:
            keys = path.split(".")
            self._open |= {".".join(keys[:count]) for count in range(1, len(keys) + 1)}
            self._open |= {
                section_path(section)
                for section, fields in categories.sections(kind).items()
                if any(field.key == keys[0] for field in fields)
            }
        self._show_rows()
        self.selected.emit(path)

    @Slot(str)
    def setSearch(self, text: str) -> None:
        self._results = profile_search.find(self._profile, text, self._part)
        self.resultsChanged.emit()

    @Slot(int)
    def showResult(self, index: int) -> None:
        """Go to the setting. If the profile does not have its kind, add that first."""
        result = self._results[index]

        def action() -> None:
            if result.part is None:
                self._add(result.kind, result.path)
            else:
                self._select(result.part, result.path)

        self._do(action)

    @Slot(bool)
    def setOnlySet(self, only: bool) -> None:
        self._only_set, self._closed = only, set()
        self._show_rows()

    @Slot(str)
    def toggle(self, path: str) -> None:
        if self._only_set:
            self._closed ^= {path}
        else:
            self._open ^= {path}
        self._show_rows()

    def _do(self, action: Callable[[], None], done: str = "") -> None:
        """Run an action that is not for one field, and show its result in the dialog."""
        try:
            action()
        except REPORTED as error:
            self._notice = describe(error)
        else:
            self._notice = done
        self.changed.emit()

    @Slot(str)
    def addPart(self, kind: str) -> None:
        self._do(lambda: self._add(kind, ""))

    def _add(self, kind: str, path: str) -> None:
        number = self._profile.add(kind)
        # The user wants to fill the fields, and most have no value yet.
        self._only_set = False
        self._select(number, path)

    @Slot()
    def dropPart(self) -> None:
        """Remove the selected part, and correct the numbers of the parts after it."""
        dropped = self._part
        self._profile.drop(dropped)
        self._rejected = {
            (number - (number > dropped), key): value
            for (number, key), value in self._rejected.items()
            if number != dropped
        }
        self.selectPart(dropped - 1)

    @Slot()
    def duplicatePart(self) -> None:
        self._do(lambda: self.selectPart(self._profile.duplicate(self._part)))

    @Slot()
    def copyPart(self) -> None:
        def action() -> None:
            QGuiApplication.clipboard().setText(self._profile.export(self._part, ".plist").decode())

        self._do(action, "Copied. The copy can contain passwords.")

    def _insert(self, settings: list[dict[str, Any]]) -> None:
        if numbers := self._profile.insert(settings):
            self.selectPart(numbers[0])

    @Slot()
    def pastePart(self) -> None:
        self._do(lambda: self._insert(editor.read_settings(QGuiApplication.clipboard().text().encode())))

    @Slot(list)
    def importFiles(self, files: list[QUrl]) -> None:
        """Import the settings in the files. If there is more than one group, the user chooses."""

        def action() -> None:
            paths = [Path(file.toLocalFile()) for file in files]
            found = [item for path in paths for item in editor.read_settings(path.read_bytes(), path.stem)]
            if len(found) > 1:
                self._candidates = found
                self.candidatesChanged.emit()
            else:
                self._insert(found)

        self._do(action)

    @Slot(list)
    def importChosen(self, numbers: list[int]) -> None:
        """The numbers of the candidates, from 0."""
        # QML has only one type of number, so these can be floats.
        self._do(lambda: self._insert([self._candidates[int(number)] for number in numbers]))

    @Slot()
    def exportPart(self) -> None:
        title = self._profile.parts()[self._part].title.replace("/", "-")
        copy = new_export(title)
        copy = copy.with_name(f"{copy.name}.plist")
        self._do(
            lambda: exports.write_new_private_file(copy, self._profile.export(self._part, ".plist")),
            f"Saved {copy}. The file can contain passwords.",
        )

    @Slot()
    def renewIdentifiers(self) -> None:
        def action() -> None:
            self._profile.renew()
            self._show_rows()

        self._do(action, "A device now installs this profile next to the earlier one, and does not replace that one.")

    @Slot(str, str)
    def setVersions(self, oldest: str, newest: str) -> None:
        self._versions = (oldest.strip(), newest.strip())
        self.changed.emit()

    # Entries of lists

    def _forget(self, path: str) -> None:
        """The numbers below this path change, so its texts that are not valid and its open entries go."""
        below = f"{path}."
        self._rejected = {
            place: value
            for place, value in self._rejected.items()
            if place[0] != self._part or not place[1].startswith(below)
        }
        self._open = {item for item in self._open if not item.startswith(below)}
        self._closed = {item for item in self._closed if not item.startswith(below)}

    @Slot(str)
    def addEntry(self, path: str) -> None:
        self._open |= {path, self._profile.add_entry(self._part, path)}
        self._closed -= {path}
        self._show_rows()

    @Slot(str)
    def removeEntry(self, path: str) -> None:
        self._forget(path.rpartition(".")[0])
        self._profile.set(self._part, path, "")
        self._show_rows()

    @Slot(str)
    def raiseEntry(self, path: str) -> None:
        self._forget(path.rpartition(".")[0])
        self._profile.raise_entry(self._part, path)
        self._show_rows()

    # Values

    @Slot(str, result=str)
    def text(self, path: str) -> str:
        """The text of a field. A text that is not valid stays, so the user can correct it."""
        if rejected := self._rejected.get((self._part, path)):
            return rejected[0]
        return editor.text_of(self._profile.field(self._part, path), self._profile.value(self._part, path))

    @Slot(str, result=bool)
    def checked(self, path: str) -> bool:
        value = self._profile.value(self._part, path)
        return bool(self._profile.field(self._part, path).default if value is None else value)

    def _choices(self, path: str) -> list[Any]:
        field = self._profile.field(self._part, path)
        item = field.item or field
        return [*self._profile.certificates()] if item.type == "reference" else [*item.choices]

    @Slot(str, result=int)
    def choice(self, path: str) -> int:
        """The position in the menu, where 0 is no value, and -1 is a value that the menu does not have."""
        value, choices = self._profile.value(self._part, path), self._choices(path)
        return 0 if value is None else choices.index(value) + 1 if value in choices else -1

    @Slot(str, int, result=bool)
    def hasOption(self, path: str, index: int) -> bool:
        value = self._profile.value(self._part, path)
        return isinstance(value, list) and self._choices(path)[index] in value

    @Slot(str, result=str)
    def problem(self, path: str) -> str:
        return self._rejected.get((self._part, path), ("", ""))[1]

    def _set(self, path: str, value: str) -> None:
        place, self._notice = (self._part, path), ""
        try:
            self._profile.set(self._part, path, value)
        except SupervisorError as error:
            self._rejected[place] = (value, describe(error))
        else:
            self._rejected.pop(place, None)
        self.changed.emit()

    @Slot(str, str)
    def setText(self, path: str, text: str) -> None:
        # A space can be a part of a password.
        password = self._profile.field(self._part, path).type == "password"
        self._set(path, text if password else text.strip())

    @Slot(str, bool)
    def setChecked(self, path: str, checked: bool) -> None:
        """A switch in its usual position needs no key."""
        field = self._profile.field(self._part, path)
        usual = checked == field.default and not field.required
        self._set(path, "" if usual else str(checked).lower())

    @Slot(str, int)
    def setChoice(self, path: str, index: int) -> None:
        self._set(path, str(self._choices(path)[index - 1]) if index > 0 else "")

    @Slot(str, int, bool)
    def setOption(self, path: str, index: int, on: bool) -> None:
        """Switch one entry on or off. Entries that the tool does not know stay."""
        value, option = self._profile.value(self._part, path), self._choices(path)[index]
        others = [item for item in cast(list[Any], value) if item != option] if isinstance(value, list) else []
        self._set(path, "\n".join(str(item) for item in ([*others, option] if on else others)))

    @Slot(str, QUrl)
    def setFile(self, path: str, file: QUrl) -> None:
        source = Path(file.toLocalFile())
        try:
            self._profile.set(self._part, path, source.read_bytes())
        except REPORTED as error:
            self._rejected[self._part, path] = ("", describe(error))
        else:
            self._rejected.pop((self._part, path), None)
            kind = self._profile.kind(self._part)
            name = "PayloadCertificateFileName"
            if kind and any(field.key == name for field in kind.fields) and not self._profile.value(self._part, name):
                self._profile.set(self._part, name, source.name)
        self._show_rows()

    # All the settings as text

    @Slot(result=str)
    def raw(self) -> str:
        return self._profile.raw(self._part)

    @Slot(str, result=str)
    def setRaw(self, text: str) -> str:
        """Replace all the settings of the part. Returns the reason if the text is not valid."""
        try:
            self._profile.set_raw(self._part, text)
        except SupervisorError as error:
            return describe(error)
        self._rejected = {place: value for place, value in self._rejected.items() if place[0] != self._part}
        self.selectPart(self._part)
        return ""

    @Slot()
    def save(self) -> None:
        try:
            editor.save(self._profile, self._path)
        except REPORTED as error:
            self._controller.show_error(f"The profile is not saved: {describe(error)}")
        else:
            self._controller.show("")
            self.saved.emit()

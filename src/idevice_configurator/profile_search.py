# ABOUTME: Searches the names of all the settings: those in a profile, and those of the kinds that it does not have.
# ABOUTME: Each result says which settings it is in and the path of its field, so the editor can go there.
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, cast

from idevice_configurator import categories, payloads
from idevice_configurator.editor import Profile
from idevice_configurator.payloads import Field, Kind

SEPARATOR = " › "  # noqa: RUF001


@dataclass(frozen=True)
class Result:
    # The number of the settings in the profile, or nothing if the profile does not have this kind.
    part: int | None
    kind: str
    # Empty if the result is the kind itself.
    path: str
    title: str
    place: str
    detail: str
    used: bool


@dataclass(frozen=True)
class _Search:
    words: tuple[str, ...]
    part: int | None
    kind: str

    def matches(self, name: str, trail: tuple[str, ...]) -> bool:
        """Each word is in the name or in the names around it, and one or more are in the name itself."""
        own, around = _plain(name), _plain(" ".join(trail))
        return any(word in own for word in self.words) and all(word in own or word in around for word in self.words)

    def field(
        self, field: Field, path: str, trail: tuple[str, ...], value: Any, target: str | None = None
    ) -> Iterator[Result]:
        """The field, and the fields in it. `target` is the list to go to if it has no entries."""
        if self.matches(f"{field.label} {field.key}", trail):
            place, notes = SEPARATOR.join(trail), payloads.notes(field)
            yield Result(self.part, self.kind, target or path, field.label, place, notes, value is not None)
        yield from self.inside(field, path, (*trail, field.label), value, target)

    def inside(
        self, field: Field, path: str, trail: tuple[str, ...], value: Any, target: str | None
    ) -> Iterator[Result]:
        values = cast(dict[str, Any], value) if isinstance(value, dict) else {}
        for item in field.fields:
            yield from self.field(item, f"{path}.{item.key}", trail, values.get(item.key), target)
        if field.item is None or not field.has_parts:
            return
        entries = cast(list[Any], value) if isinstance(value, list) else []
        for index, entry in enumerate(entries):
            yield from self.inside(field.item, f"{path}.{index}", (*trail, str(index + 1)), entry, target)
        if not entries:
            yield from self.inside(field.item, path, trail, None, target or path)


def _plain(text: str) -> str:
    """The text also without hyphens, so "wifi" finds "Wi-Fi"."""
    text = text.casefold()
    return f"{text} {text.replace('-', '')}"


def _in_part(profile: Profile, number: int, words: tuple[str, ...]) -> Iterator[Result]:
    kind, part, settings = profile.kind(number), profile.parts()[number], profile.settings(number)
    title = "General" if number == 0 else part.title
    search = _Search(words, number, kind.name if kind and number else "")
    if number and search.matches(title, ()):
        yield Result(number, search.kind, "", title, part.detail, "", True)
    if kind:
        place = f"{title}: {part.detail}" if number and part.detail else title
        yield from _in_kind(search, kind, place, settings)


def _in_kind(search: _Search, kind: Kind, place: str, settings: dict[str, Any]) -> Iterator[Result]:
    for section, fields in categories.sections(kind).items():
        # All kinds have these fields, so each kind that is not in the profile would give a result.
        if section == categories.DETAILS and search.part is None:
            continue
        trail = (place, section) if section else (place,)
        for field in fields:
            yield from search.field(field, field.key, trail, settings.get(field.key))


def find(profile: Profile, text: str, selected: int = 0) -> list[Result]:
    """First the selected settings, then the others in the profile, and then the kinds that it does not have."""
    words = tuple(text.casefold().split())
    if not words:
        return []
    numbers = sorted(range(len(profile.groups) + 1), key=lambda number: number != selected)
    found = [result for number in numbers for result in _in_part(profile, number, words)]
    present = {kind.name for number in numbers if number and (kind := profile.kind(number))}
    for kind in payloads.kinds().values():
        if kind.name in present:
            continue
        search = _Search(words, None, kind.name)
        if search.matches(kind.label, ()):
            notes = payloads.notes(kind)
            found.append(Result(None, kind.name, "", kind.label, categories.group_of(kind.name), notes, False))
        found.extend(_in_kind(search, kind, kind.label, {}))
    return found

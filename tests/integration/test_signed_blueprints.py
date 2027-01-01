# ABOUTME: Integration tests: blueprints with signed profiles, against the files in an isolated home directory.
# ABOUTME: They cover the order of the steps, and the checks before a device gets anything.
from pathlib import Path

import pytest
from certificates import sign

from idevice_configurator import blueprints, identity, profiles
from idevice_configurator.editor import Profile
from idevice_configurator.errors import SupervisorError


def add(folder: Path, name: str, content: bytes) -> None:
    file = folder / name
    file.write_bytes(content)
    blueprints.add("class", file)


def test_a_signed_profile_that_locks_to_one_app_is_the_last_step(home: Path, tmp_path: Path) -> None:
    del home
    blueprints.create("class")
    add(tmp_path, "alone.mobileconfig", sign(profiles.kiosk("com.example.notes")))
    add(tmp_path, "restrict.mobileconfig", profiles.restrictions(["allowCamera"], []))
    steps = blueprints.check("class", identity.create("work", "Example Org"))
    assert [item.path.name for item in steps] == ["restrict.mobileconfig", "alone.mobileconfig"]


def test_a_signed_profile_and_its_unsigned_copy_are_not_applied_together(home: Path, tmp_path: Path) -> None:
    del home
    content = profiles.restrictions(["allowCamera"], [])
    blueprints.create("class")
    add(tmp_path, "a.mobileconfig", content)
    add(tmp_path, "b.mobileconfig", sign(content))
    with pytest.raises(SupervisorError, match="same identifier"):
        blueprints.check("class", identity.create("work", "Example Org"))


def test_an_incomplete_signed_profile_is_not_applied(home: Path, tmp_path: Path) -> None:
    del home
    blueprints.create("class")
    add(tmp_path, "empty.mobileconfig", sign(Profile.create("Home").dump()))
    with pytest.raises(SupervisorError, match="no settings"):
        blueprints.check("class", identity.create("work", "Example Org"))

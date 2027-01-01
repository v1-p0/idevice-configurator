# ABOUTME: Unit tests for the configuration profiles the tool builds: restrictions and single-app (kiosk) mode.
# ABOUTME: They check the payload types and keys that Apple's device management schema defines.
import plistlib

import pytest

from idevice_configurator import profiles
from idevice_configurator.errors import SupervisorError


def test_restrictions_set_only_the_requested_keys() -> None:
    profile = plistlib.loads(profiles.restrictions(deny=["allowCamera"], force=["forceEncryptedBackup"]))
    (payload,) = profile["PayloadContent"]
    assert payload["PayloadType"] == "com.apple.applicationaccess"
    assert payload["allowCamera"] is False
    assert payload["forceEncryptedBackup"] is True
    assert [key for key in payload if key.startswith(("allow", "force"))] == ["allowCamera", "forceEncryptedBackup"]


def test_misspelled_restriction_is_rejected() -> None:
    with pytest.raises(SupervisorError, match="allowCamra"):
        profiles.restrictions(deny=["allowCamra"], force=[])


def test_empty_restrictions_are_rejected() -> None:
    with pytest.raises(SupervisorError, match="at least one"):
        profiles.restrictions(deny=[], force=[])


def test_kiosk_locks_the_device_to_one_app() -> None:
    profile = plistlib.loads(profiles.kiosk("com.example.notes"))
    (payload,) = profile["PayloadContent"]
    assert payload["PayloadType"] == "com.apple.app.lock"
    assert payload["App"] == {"Identifier": "com.example.notes"}


def test_rebuilding_a_profile_keeps_its_identifier_so_it_replaces_the_old_one() -> None:
    first, second = (plistlib.loads(profiles.kiosk(app)) for app in ("com.example.a", "com.example.b"))
    assert first["PayloadIdentifier"] == second["PayloadIdentifier"]
    assert first["PayloadUUID"] != second["PayloadUUID"]

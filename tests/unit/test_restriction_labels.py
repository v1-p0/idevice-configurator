# ABOUTME: Unit tests of the readable names of restrictions in the app.
# ABOUTME: Each key needs its own name, because two equal names would hide which restriction is meant.
import pytest

from idevice_configurator import profiles


@pytest.mark.parametrize(
    ("key", "label"),
    [
        ("allowCamera", "Forbid camera"),
        ("allowAirDrop", "Forbid AirDrop"),
        ("allowUSBRestrictedMode", "Forbid USB restricted mode"),
        ("allowAssistantWhileLocked", "Forbid Siri while locked"),
        ("allowiTunes", "Forbid iTunes"),
        ("allowESIMModification", "Forbid eSIM modification"),
        ("allowUIAppInstallation", "Forbid app installation from the App Store"),
        ("forceEncryptedBackup", "Force encrypted backup"),
        ("forceWiFiPowerOn", "Force Wi-Fi power on"),
    ],
)
def test_a_restriction_has_a_readable_name(key: str, label: str) -> None:
    assert profiles.restriction_label(key) == label


def test_all_names_are_different() -> None:
    keys = profiles.DENY_KEYS | profiles.FORCE_KEYS
    assert len({profiles.restriction_label(key).casefold() for key in keys}) == len(keys)

# ABOUTME: Unit tests for the editor of configuration profiles: its fields, its checks and what it keeps.
# ABOUTME: The payload types and keys are those of Apple's device management schema.
import datetime
import plistlib
from typing import Any

import pytest
from certificates import certificate, sign
from cryptography.hazmat.primitives import serialization
from system import read_time_zone

from idevice_configurator import editor, payloads, profiles
from idevice_configurator.editor import Profile
from idevice_configurator.errors import SupervisorError


def saved(profile: Profile) -> dict[str, Any]:
    return plistlib.loads(profile.dump())


def test_a_profile_is_created_with_the_keys_that_apple_requires() -> None:
    content = saved(Profile.create("Home"))
    assert content["PayloadType"] == "Configuration"
    assert content["PayloadVersion"] == 1
    assert content["PayloadDisplayName"] == "Home"
    assert content["PayloadIdentifier"].startswith("idevice-configurator.")
    assert content["PayloadContent"] == []


def test_two_profiles_with_the_same_name_do_not_replace_each_other() -> None:
    first, second = saved(Profile.create("Home")), saved(Profile.create("Home"))
    assert first["PayloadIdentifier"] != second["PayloadIdentifier"]


def test_a_saved_change_keeps_the_identifier_so_it_replaces_the_installed_profile() -> None:
    profile = Profile.create("Home")
    profile.add("wi-fi")
    before = saved(profile)
    after = saved(Profile.load(plistlib.dumps(before)))
    assert after["PayloadIdentifier"] == before["PayloadIdentifier"]
    assert after["PayloadUUID"] != before["PayloadUUID"]
    # Other payloads can refer to this one.
    assert after["PayloadContent"][0]["PayloadUUID"] == before["PayloadContent"][0]["PayloadUUID"]


def test_each_kind_can_be_added_and_makes_a_payload_of_apples_type() -> None:
    for name, kind in payloads.kinds().items():
        profile = Profile.create("Home")
        profile.add(name)
        (payload,) = saved(profile)["PayloadContent"]
        assert payload["PayloadType"] == kind.payload_type
        assert {"PayloadIdentifier", "PayloadUUID", "PayloadVersion"} <= payload.keys()


def test_fields_are_written_with_apples_types_and_nesting() -> None:
    profile = Profile.create("Home")
    dns = profile.add("dns-settings")
    profile.set(dns, "DNSSettings.DNSProtocol", "TLS")
    profile.set(dns, "DNSSettings.ServerName", "dns.example.com")
    profile.set(dns, "DNSSettings.ServerAddresses", "192.0.2.1\n2001:db8::1")
    passcode = profile.add("passcode")
    profile.set(passcode, "minLength", "8")
    profile.set(passcode, "forcePIN", "true")
    first, second = saved(profile)["PayloadContent"]
    assert first["DNSSettings"] == {
        "DNSProtocol": "TLS",
        "ServerName": "dns.example.com",
        "ServerAddresses": ["192.0.2.1", "2001:db8::1"],
    }
    assert second["minLength"] == 8
    assert second["forcePIN"] is True


def test_an_empty_value_removes_the_key_and_an_empty_group() -> None:
    profile = Profile.create("Home")
    app = profile.add("app-lock")
    profile.set(app, "App.Identifier", "com.example.notes")
    profile.set(app, "App.Identifier", "")
    assert "App" not in saved(profile)["PayloadContent"][0]


@pytest.mark.parametrize(
    ("kind", "key", "value", "message"),
    [
        ("passcode", "minLength", "17", "0 to 16"),
        ("passcode", "minLength", "many", "0 to 16"),
        ("passcode", "forcePIN", "maybe", "true or false"),
        ("wi-fi", "EncryptionType", "WPA9", "WPA2"),
        ("wi-fi", "SSID", "Home", "SSID"),
        ("web-clip", "URL", "example.com", "https://"),
        ("certificate-root", "PayloadContent", b"text", "certificate"),
        ("web-clip", "Icon", b"GIF89a", "PNG"),
        ("wi-fi", "PayloadCertificateUUID", "abc", "form"),
        ("wi-fi", "EAPClientConfiguration.AcceptEAPTypes", "13\n99", "one of 13"),
        ("wi-fi", "EAPClientConfiguration", "x", "fields of its own"),
        ("home-screen-layout", "Pages.1.0.Type", "Folder", "only 0 entries"),
        ("web-content-filter", "VendorConfig", "<dict><key>", "property list"),
    ],
)
def test_wrong_values_are_refused_and_change_nothing(kind: str, key: str, value: str | bytes, message: str) -> None:
    profile = Profile.create("Home")
    number = profile.add(kind)
    before = saved(profile)["PayloadContent"]
    with pytest.raises(SupervisorError, match=message):
        profile.set(number, key, value)
    assert saved(profile)["PayloadContent"] == before


def test_missing_values_are_named() -> None:
    profile = Profile.create("Home")
    assert profile.problems() == ["The profile has no settings."]
    proxy = profile.add("global-http-proxy")
    assert profile.problems() == [
        "Global HTTP Proxy: Proxy server is missing.",
        "Global HTTP Proxy: Proxy server port is missing.",
    ]
    profile.set(proxy, "ProxyType", "Auto")
    assert profile.problems() == []


def test_a_certificate_is_stored_in_binary_form() -> None:
    made = certificate()
    der = made.public_bytes(serialization.Encoding.DER)
    for content in (der, made.public_bytes(serialization.Encoding.PEM)):
        profile = Profile.create("Home")
        profile.set(profile.add("certificate-root"), "PayloadContent", content)
        assert saved(profile)["PayloadContent"][0]["PayloadContent"] == der


def test_a_restriction_uses_the_key_of_apple() -> None:
    profile = Profile.create("Home")
    number = profile.add("restrictions")
    assert profile.problems() == ["Restrictions: nothing is set."]
    profile.set(number, "allowCamera", "false")
    profile.set(number, "forceEncryptedBackup", "true")
    (payload,) = saved(profile)["PayloadContent"]
    assert payload["allowCamera"] is False
    assert payload["forceEncryptedBackup"] is True
    assert profile.problems() == []


def test_a_kind_that_apple_allows_once_is_not_added_again() -> None:
    profile = Profile.create("Home")
    profile.add("app-lock")
    with pytest.raises(SupervisorError, match="only one"):
        profile.add("app-lock")
    profile.add("wi-fi")
    profile.add("wi-fi")


def test_the_profile_itself_has_fields() -> None:
    profile = Profile.create("Home")
    profile.set(0, "PayloadOrganization", "Example")
    profile.set(0, "PayloadRemovalDisallowed", "true")
    content = saved(profile)
    assert content["PayloadOrganization"] == "Example"
    assert content["PayloadRemovalDisallowed"] is True
    with pytest.raises(SupervisorError, match="cannot be removed"):
        profile.drop(0)


def test_settings_that_the_editor_does_not_know_are_kept() -> None:
    content = plistlib.loads(profiles.kiosk("com.example.notes"))
    content["ConsentText"] = {"default": "Hello"}
    content["PayloadContent"][0]["App"]["Options"] = {"Unknown": 7}
    unknown = {"PayloadType": "com.example.other", "PayloadIdentifier": "x", "PayloadUUID": "y", "Setting": [1, 2]}
    content["PayloadContent"].append(unknown)
    profile = Profile.load(plistlib.dumps(content))
    profile.set(1, "App.Identifier", "com.example.maps")
    after = saved(profile)
    assert after["ConsentText"] == {"default": "Hello"}
    assert after["PayloadContent"][0]["App"] == {"Identifier": "com.example.maps", "Options": {"Unknown": 7}}
    assert after["PayloadContent"][1] == unknown
    assert [part.title for part in profile.parts()] == ["Single App Mode", "App Lock", "com.example.other"]
    with pytest.raises(SupervisorError, match="does not know"):
        profile.set(2, "Setting", "1")


def test_settings_are_removed_by_number() -> None:
    profile = Profile.create("Home")
    profile.add("wi-fi")
    profile.add("passcode")
    profile.drop(1)
    assert [part.title for part in profile.parts()] == ["Home", "Passcode"]
    with pytest.raises(SupervisorError, match="number 2"):
        profile.drop(2)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"\x30\x82\x01\x00signed", "signed"),
        (b"hello", "not a configuration profile"),
        (plistlib.dumps([1]), "not a configuration profile"),
        (plistlib.dumps({"PayloadType": "Configuration", "PayloadContent": ["x"]}), "not a configuration profile"),
        (plistlib.dumps({"PayloadType": "Configuration", "EncryptedPayloadContent": b"x"}), "encrypted"),
    ],
)
def test_files_that_cannot_be_edited_are_refused_with_the_reason(content: bytes, message: str) -> None:
    with pytest.raises(SupervisorError, match=message):
        Profile.load(content)


def test_values_with_an_unexpected_type_do_not_break_the_editor() -> None:
    content = plistlib.loads(profiles.kiosk("com.example.notes"))
    content["PayloadContent"][0]["App"] = "text"
    profile = Profile.load(plistlib.dumps(content))
    assert profile.problems() == ["App Lock: App › Identifier is missing."]  # noqa: RUF001
    profile.set(1, "App.Identifier", "com.example.notes")
    assert saved(profile)["PayloadContent"][0]["App"] == {"Identifier": "com.example.notes"}


def test_nested_lists_are_built_moved_and_removed() -> None:
    profile = Profile.create("Home")
    number = profile.add("home-screen-layout")
    page = profile.add_entry(number, "Pages")
    for app in ("com.example.a", "com.example.b"):
        icon = profile.add_entry(number, page)
        profile.set(number, f"{icon}.BundleID", app)
    profile.raise_entry(number, "Pages.0.1")
    icons = [{"Type": "Application", "BundleID": f"com.example.{name}"} for name in ("b", "a")]
    assert saved(profile)["PayloadContent"][0]["Pages"] == [icons]
    profile.set(number, "Pages.0.0", "")
    assert saved(profile)["PayloadContent"][0]["Pages"] == [icons[1:]]
    profile.set(number, "Pages.0", "")
    assert "Pages" not in saved(profile)["PayloadContent"][0]


def test_missing_values_in_an_entry_are_named_with_its_number() -> None:
    profile = Profile.create("Home")
    number = profile.add("airplay")
    profile.add_entry(number, "Passwords")
    assert any("Passwords 1" in problem for problem in profile.problems())


def test_all_types_of_values_are_written_and_shown_as_text() -> None:
    values = {
        ("general", "RemovalDate"): "2027-01-31T12:00",
        ("general", "ConsentText"): "default=Hello\nde=Hallo = Welt",
        ("wi-fi", "EAPClientConfiguration.AcceptEAPTypes"): "13\n25",
        ("wi-fi", "ProxyServerPort"): "8080",
        ("restrictions", "safariAcceptCookies"): "1.5",
        ("restrictions", "allowCamera"): "false",
        ("web-content-filter", "VendorConfig"): "<dict>\n\t<key>A</key>\n\t<integer>1</integer>\n</dict>",
        ("certificate-transparency", "DisabledForDomains"): "",
        ("declarations", "Declarations"): "AAEC",
    }
    for (kind, path), text in values.items():
        profile = Profile.create("Home")
        number = 0 if kind == "general" else profile.add(kind)
        profile.set(number, path, text)
        again = Profile.load(profile.dump())
        assert editor.text_of(again.field(number, path), again.value(number, path)) == text


def test_a_certificate_can_be_chosen_by_its_name() -> None:
    profile = Profile.create("Home")
    number = profile.add("certificate-root")
    profile.set(number, "PayloadContent", certificate().public_bytes(serialization.Encoding.DER))
    ((uuid, name),) = profile.certificates().items()
    assert name == "Certificate (Root) Test"
    wifi = profile.add("wi-fi")
    profile.set(wifi, "PayloadCertificateUUID", uuid)
    assert profile.value(wifi, "PayloadCertificateUUID") == uuid


def test_kinds_with_the_same_payload_type_are_told_apart() -> None:
    profile = Profile.create("Home")
    profile.add("extensible-single-sign-on")
    profile.add("extensible-single-sign-on-kerberos")
    kinds = [part.kind for part in Profile.load(profile.dump()).parts()]
    assert kinds[1:] == ["extensible-single-sign-on", "extensible-single-sign-on-kerberos"]


def test_any_payload_type_is_edited_as_a_property_list() -> None:
    profile = Profile.create("Home")
    number = profile.add("com.example.other")
    assert profile.problems() == ["com.example.other: nothing is set."]
    profile.set_raw(number, "<dict><key>Port</key><integer>1</integer><key>PayloadType</key><string>x</string></dict>")
    (payload,) = saved(profile)["PayloadContent"]
    assert (payload["Port"], payload["PayloadType"]) == (1, "com.example.other")
    assert "<key>Port</key>" in profile.raw(number)
    assert "PayloadUUID" not in profile.raw(number)
    for wrong in ("<array/>", "text", '<!DOCTYPE x [<!ENTITY a "b">]><dict/>'):
        with pytest.raises(SupervisorError):
            profile.set_raw(number, wrong)
    with pytest.raises(SupervisorError, match="Unknown kind"):
        profile.add("nothing")


def test_secrets_are_hidden_at_each_level() -> None:
    profile = Profile.create("Home")
    number = profile.add("wi-fi")
    profile.set(number, "Password", "one")
    profile.set(number, "EAPClientConfiguration.UserPassword", "two")
    shown = str(profile.visible(number))
    assert "one" not in shown
    assert "two" not in shown
    assert "(hidden)" in shown


def test_the_name_and_description_of_settings_are_edited() -> None:
    profile = Profile.create("Home")
    number = profile.add("passcode")
    profile.set(number, "PayloadDisplayName", "Rules")
    profile.set(number, "PayloadDescription", "For pupils")
    (payload,) = saved(profile)["PayloadContent"]
    assert (payload["PayloadDisplayName"], payload["PayloadDescription"]) == ("Rules", "For pupils")
    restrictions = profile.add("restrictions")
    profile.set(restrictions, "PayloadDescription", "Only a text")
    assert profile.problems() == ["Restrictions: nothing is set."]
    profile.set(number, "PayloadIdentifier", "")
    assert "Passcode: Payload identifier is missing." in profile.problems()


@pytest.mark.parametrize(
    ("kind", "values", "missing"),
    [
        ("vpn", {"VPNType": "IKEv2", "UserDefinedName": "a"}, "IKEv2"),
        ("vpn", {"VPNType": "VPN", "UserDefinedName": "a", "VPN.RemoteAddress": "b"}, "VPN subtype"),
        ("wi-fi", {"SSID_STR": "a", "ProxyType": "Manual", "ProxyServer": "b"}, "Proxy server port"),
        ("web-content-filter", {"FilterType": "Plugin", "UserDefinedName": "a"}, "Plugin bundle ID"),
        ("extensible-single-sign-on", {"ExtensionIdentifier": "a", "Type": "Redirect"}, "URLs"),
    ],
)
def test_a_value_that_another_value_needs_is_named(kind: str, values: dict[str, str], missing: str) -> None:
    profile = Profile.create("Home")
    number = profile.add(kind)
    for path, value in values.items():
        profile.set(number, path, value)
    label = payloads.kinds()[kind].label
    assert any(p.startswith(f"{label}: ") and missing.casefold() in p.casefold() for p in profile.problems())


def test_a_port_is_needed_only_with_its_proxy() -> None:
    profile = Profile.create("Home")
    number = profile.add("vpn")
    before = len(profile.problems())
    profile.set(number, "Proxies.HTTPEnable", "0")
    assert len(profile.problems()) == before
    profile.set(number, "Proxies.HTTPProxy", "proxy.example.com")
    assert len(profile.problems()) == before + 1


def with_certificate() -> Profile:
    profile = Profile.create("Office")
    root = profile.add("certificate-root")
    profile.set(root, "PayloadContent", certificate().public_bytes(serialization.Encoding.DER))
    wifi = profile.add("wi-fi")
    profile.set(wifi, "SSID_STR", "Office")
    profile.set(wifi, "EAPClientConfiguration.PayloadCertificateAnchorUUID", next(iter(profile.certificates())))
    profile.set(wifi, "EAPClientConfiguration.AcceptEAPTypes", "13")
    return profile


def test_a_reference_to_a_certificate_that_is_not_there_is_named() -> None:
    profile = with_certificate()
    assert profile.problems() == []
    profile.drop(1)
    (problem,) = profile.problems()
    assert "certificate that is not in the profile" in problem


def test_settings_for_other_versions_of_ios_are_named() -> None:
    profile = Profile.create("Home")
    number = profile.add("restrictions")
    profile.set(number, "allowCamera", "false")
    assert profile.unsupported("12", "18") == []
    acme = profile.add("acme-certificate")
    assert any("ACME Certificate: " in line and "16.0" in line for line in profile.unsupported("15", ""))
    assert profile.unsupported("16", "") == []
    profile.drop(acme)
    profile.add("passcode")
    assert profile.unsupported("16", "26.1") == []
    assert any(line.startswith("Passcode: ") and "27.0" in line for line in profile.unsupported("16", "27"))
    for wrong in ("x", "1.2.3.4", "-1", "٣"):
        with pytest.raises(SupervisorError, match="version"):
            profile.unsupported(wrong, "")
    with pytest.raises(SupervisorError, match="older"):
        profile.unsupported("18", "17")


def test_imported_settings_get_their_own_identifiers_and_keep_their_references() -> None:
    source = with_certificate()
    target = Profile.create("Home")
    content = source.dump()
    assert target.insert(editor.read_settings(content)) == [1, 2]
    assert target.insert(editor.read_settings(content)) == [3, 4]
    assert target.problems() == []
    root, wifi, second_root, second_wifi = saved(target)["PayloadContent"]
    assert wifi["EAPClientConfiguration"]["PayloadCertificateAnchorUUID"] == [root["PayloadUUID"]]
    assert second_wifi["EAPClientConfiguration"]["PayloadCertificateAnchorUUID"] == [second_root["PayloadUUID"]]
    assert len({item[key] for item in (root, wifi, second_root, second_wifi) for key in ("PayloadUUID",)}) == 4
    assert len({item["PayloadIdentifier"] for item in (root, wifi, second_root, second_wifi)}) == 4


def test_a_second_group_of_a_single_kind_is_not_imported_and_nothing_changes() -> None:
    source, target = Profile.create("One"), Profile.create("Two")
    source.add("wi-fi")
    source.add("app-lock")
    target.add("app-lock")
    with pytest.raises(SupervisorError, match="only one"):
        target.insert(editor.read_settings(source.dump()))
    assert len(target.parts()) == 2


@pytest.mark.parametrize("content", [b'{"minLength": 6}', plistlib.dumps({"minLength": 6})])
def test_plain_settings_are_imported_with_a_kind_or_a_file_name(content: bytes) -> None:
    for name in ("passcode", "com.apple.mobiledevice.passwordpolicy"):
        profile = Profile.create("Home")
        profile.insert(editor.read_settings(content, name))
        assert [part.kind for part in profile.parts()] == ["general", "passcode"]
        assert profile.value(1, "minLength") == 6
    with pytest.raises(SupervisorError, match="kind"):
        editor.read_settings(content)


@pytest.mark.parametrize(
    "content",
    [b"{", b"[1]", b'{"PayloadType": "a.b", "x": null}', b'{"PayloadType": 1}', b"text", b"{" * 100000, b"\xff{"],
)
def test_content_without_settings_is_refused(content: bytes) -> None:
    with pytest.raises(SupervisorError):
        editor.read_settings(content)


def test_a_signed_profile_opens_only_if_the_caller_expects_it() -> None:
    content = profiles.kiosk("com.example.notes")
    signed = sign(content)
    with pytest.raises(SupervisorError, match="signed"):
        Profile.load(signed)
    assert Profile.load(signed, signed=True).settings(1) == plistlib.loads(content)["PayloadContent"][0]
    assert Profile.load(content, signed=True).settings(0) == plistlib.loads(content)


def test_a_signed_file_that_is_no_profile_is_refused() -> None:
    with pytest.raises(SupervisorError, match="not a configuration profile"):
        Profile.load(sign(b"hello"), signed=True)


def test_settings_are_read_from_a_signed_profile() -> None:
    content = profiles.kiosk("com.example.notes")
    assert editor.read_settings(sign(content)) == plistlib.loads(content)["PayloadContent"]


def test_damaged_signed_settings_are_refused_with_the_reason() -> None:
    with pytest.raises(SupervisorError, match="signed"):
        editor.read_settings(b"\x30\x82\x01\x00signed")


def test_settings_are_exported_and_imported_again() -> None:
    profile = Profile.create("Home")
    number = profile.add("passcode")
    profile.set(number, "minLength", "6")
    for suffix in (".plist", ".json"):
        (settings,) = editor.read_settings(profile.export(number, suffix))
        assert (settings["PayloadType"], settings["minLength"]) == (payloads.kinds()["passcode"].payload_type, 6)
    with pytest.raises(SupervisorError, match=r"\.plist or \.json"):
        profile.export(number, ".txt")
    with pytest.raises(SupervisorError, match="JSON"):
        with_certificate().export(1, ".json")
    with pytest.raises(SupervisorError, match="number 0"):
        profile.export(0, ".plist")


def test_a_renewed_profile_is_another_profile_with_the_same_settings() -> None:
    profile = with_certificate()
    before = saved(profile)
    profile.renew()
    after = saved(profile)
    assert after["PayloadIdentifier"] != before["PayloadIdentifier"]
    for old, renewed in zip(before["PayloadContent"], after["PayloadContent"], strict=True):
        assert old["PayloadUUID"] != renewed["PayloadUUID"]
        assert old["PayloadIdentifier"] != renewed["PayloadIdentifier"]
    assert profile.problems() == []


def test_settings_are_duplicated() -> None:
    profile = with_certificate()
    assert profile.duplicate(2) == 3
    _, wifi, copy = saved(profile)["PayloadContent"]
    assert (copy["SSID_STR"], copy["EAPClientConfiguration"]) == (wifi["SSID_STR"], wifi["EAPClientConfiguration"])
    assert copy["PayloadUUID"] != wifi["PayloadUUID"]
    with pytest.raises(SupervisorError, match="number 0"):
        profile.duplicate(0)


def test_optional_groups_are_empty_until_the_user_fills_them() -> None:
    profile = Profile.create("Home")
    number = profile.add("vpn")
    assert not {"VPN", "IKEv2", "DNS"} & profile.settings(number).keys()
    values = {"VPNType": "VPN", "UserDefinedName": "a", "VPNSubType": "com.example.vpn", "VPN.RemoteAddress": "b"}
    for path, value in values.items():
        profile.set(number, path, value)
    assert profile.problems() == []


@pytest.mark.parametrize("text", ["0001-01-01", "9999-12-31T23:59-10:00", "0001-01-01T00:00+10:00"])
def test_a_date_outside_of_the_calendar_is_refused(text: str) -> None:
    with pytest.raises(SupervisorError, match="date"):
        Profile.create("Home").set(0, "RemovalDate", text if "T" in text else f"{text}T00:00+14:00")


@pytest.mark.parametrize("moment", [datetime.datetime(1, 1, 1), datetime.datetime(9999, 12, 31, 23, 59)])
@pytest.mark.parametrize("zone", ["UTC+12", "UTC-12"])
def test_the_first_and_the_last_date_are_shown(
    monkeypatch: pytest.MonkeyPatch, zone: str, moment: datetime.datetime
) -> None:
    monkeypatch.setenv("TZ", zone)
    read_time_zone()
    try:
        assert editor.text_of(Profile.create("Home").field(0, "RemovalDate"), moment)[:2] in ("00", "99")
    finally:
        monkeypatch.undo()
        read_time_zone()


def test_settings_with_wrong_values_can_be_opened_checked_and_copied() -> None:
    wrong = {"PayloadType": "com.apple.wifi.managed", "PayloadCertificateUUID": ["x"]}
    content = {"PayloadType": "Configuration", "PayloadContent": [{}, wrong]}
    profile = Profile.load(plistlib.dumps(content))
    assert any("refers to a certificate" in problem for problem in profile.problems())
    assert profile.duplicate(1) == 3
    profile.renew()
    assert len({group["PayloadIdentifier"] for group in saved(profile)["PayloadContent"]}) == 3


@pytest.mark.parametrize("text", ["a\x01b", "a\ud800b"])
def test_text_that_a_property_list_cannot_contain_is_refused(text: str) -> None:
    profile = Profile.create("Home")
    with pytest.raises(SupervisorError, match="description"):
        profile.set(0, "PayloadDescription", text)
    assert saved(profile)
    with pytest.raises(SupervisorError):
        Profile.create(text)
    with pytest.raises(SupervisorError):
        profiles.wifi(text, "", hidden=False)


@pytest.mark.parametrize("value", ["\x01", plistlib.UID(3)])
def test_a_binary_profile_that_cannot_be_saved_is_refused(value: object) -> None:
    part = {"PayloadType": "com.example.x", "key": value}
    content = {"PayloadType": "Configuration", "PayloadContent": [part]}
    with pytest.raises(SupervisorError):
        Profile.load(plistlib.dumps(content, fmt=plistlib.FMT_BINARY))

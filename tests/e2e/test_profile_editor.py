# ABOUTME: End-to-end tests of the commands that create and edit a configuration profile.
# ABOUTME: They run the real command, and install the result on the simulated iPhone.
import json
import plistlib
from pathlib import Path

from certificates import sign, signer
from commands import run
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs7, pkcs12
from simulator import SimulatedIPhone
from system import is_private


def test_a_profile_is_created_edited_and_installed(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file = tmp_path / "home.mobileconfig"
    run("profile", "create", file, "Home")
    assert is_private(file)
    assert "already exists" in run("profile", "create", file, "Home", code=1).stderr
    run("profile", "add", file, "wi-fi", "SSID_STR=Garden", "Password", stdin="long password\n")
    run("profile", "add", file, "passcode", "minLength=6", "forcePIN=true")
    run("profile", "edit", file, 2, "minLength=8")
    run("profile", "edit", file, 0, "PayloadOrganization=Example")
    assert is_private(file)
    run("profile", "install", file)
    (installed,) = iphone.profiles.values()
    wifi, passcode = installed["PayloadContent"]
    assert installed["PayloadOrganization"] == "Example"
    assert (wifi["SSID_STR"], wifi["Password"]) == ("Garden", "long password")
    assert (passcode["minLength"], passcode["forcePIN"]) == (8, True)


def test_show_lists_the_settings_and_hides_passwords(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "home.mobileconfig"
    run("profile", "create", file, "Home")
    run("profile", "add", file, "wi-fi", "SSID_STR=Garden", "Password", stdin="long password\n")
    result = run("--json", "profile", "show", file)
    assert "long password" not in result.stdout
    general, wifi = json.loads(result.stdout)
    assert (general["number"], general["settings"]["PayloadDisplayName"]) == (0, "Home")
    assert (wifi["number"], wifi["kind"], wifi["settings"]["SSID_STR"]) == (1, "wi-fi", "Garden")
    assert wifi["settings"]["Password"] == "(hidden)"
    assert "long password" not in run("profile", "show", file).stdout


def test_a_password_on_the_command_line_is_refused(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "home.mobileconfig"
    run("profile", "create", file, "Home")
    before = file.read_bytes()
    result = run("profile", "add", file, "wi-fi", "SSID_STR=Garden", "Password=secret", code=1)
    assert "asks for it" in result.stderr
    assert "secret" not in result.stderr
    assert file.read_bytes() == before


def test_incomplete_or_wrong_settings_do_not_change_the_file(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "home.mobileconfig"
    run("profile", "create", file, "Home")
    before = file.read_bytes()
    assert "nothing is set" in run("profile", "add", file, "wi-fi", code=1).stderr
    assert "Label is missing" in run("profile", "add", file, "web-clip", code=1).stderr
    assert "0 to 16" in run("profile", "add", file, "passcode", "minLength=99", code=1).stderr
    assert "KEY=VALUE" in run("profile", "add", file, "passcode", "minLength", code=1).stderr
    assert file.read_bytes() == before


def test_repeated_keys_make_a_list(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "dns.mobileconfig"
    run("profile", "create", file, "DNS")
    servers = [f"DNSSettings.{item}" for item in ("ServerName=dns.example.com", "ServerAddresses=192.0.2.1")]
    servers.append("DNSSettings.ServerAddresses=2001:db8::1")
    run("profile", "add", file, "dns-settings", "DNSSettings.DNSProtocol=TLS", *servers)
    (payload,) = plistlib.loads(file.read_bytes())["PayloadContent"]
    assert payload["DNSSettings"]["ServerAddresses"] == ["192.0.2.1", "2001:db8::1"]


def test_a_file_is_read_for_a_field_that_needs_one(home: Path, tmp_path: Path) -> None:
    del home
    file, icon = tmp_path / "clip.mobileconfig", tmp_path / "icon.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\nicon")
    run("profile", "create", file, "Clip")
    run("profile", "add", file, "web-clip", "Label=Help", "URL=https://example.com/a=b", f"Icon={icon}")
    (payload,) = plistlib.loads(file.read_bytes())["PayloadContent"]
    assert payload["Icon"] == icon.read_bytes()
    assert payload["URL"] == "https://example.com/a=b"


def test_settings_are_dropped_and_the_kinds_are_listed(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "home.mobileconfig"
    run("profile", "create", file, "Home")
    run("profile", "add", file, "passcode", "minLength=6")
    assert run("profile", "edit", file, 1, "minLength=7").stderr == ""
    run("profile", "drop", file, 1)
    assert "no settings" in run("profile", "edit", file, 0, "PayloadDescription=Empty").stderr
    assert plistlib.loads(file.read_bytes())["PayloadContent"] == []
    kinds = json.loads(run("--json", "profile", "kinds").stdout)
    assert {"wi-fi", "passcode", "restrictions", "vpn", "general"} <= {row["kind"] for row in kinds}
    fields = json.loads(run("--json", "profile", "kinds", "passcode").stdout)
    assert next(row for row in fields if row["key"] == "minLength")["values"] == "a number, 0 to 16"
    assert "Unknown kind" in run("profile", "kinds", "nothing", code=1).stderr


def test_a_signed_profile_is_not_edited(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "signed.mobileconfig"
    file.write_bytes(b"\x30\x82\x01\x00signed")
    assert "signed" in run("profile", "add", file, "passcode", "minLength=6", code=1).stderr
    assert file.read_bytes() == b"\x30\x82\x01\x00signed"


def test_nested_entries_and_other_payload_types_are_set(home: Path, tmp_path: Path) -> None:
    del home
    file, raw = tmp_path / "home.mobileconfig", tmp_path / "raw.plist"
    raw.write_bytes(plistlib.dumps({"Port": 1}))
    run("profile", "create", file, "Home")
    icons = ["Pages.0.0.Type=Application", "Pages.0.0.BundleID=com.example.a", "Pages.0.1.Type=Folder"]
    run("profile", "add", file, "home-screen-layout", *icons)
    run("profile", "add", file, "com.example.other", "--raw", raw)
    layout, other = plistlib.loads(file.read_bytes())["PayloadContent"]
    assert layout["Pages"] == [[{"Type": "Application", "BundleID": "com.example.a"}, {"Type": "Folder"}]]
    assert (other["PayloadType"], other["Port"]) == ("com.example.other", 1)
    rows = json.loads(run("--json", "profile", "kinds", "vpn").stdout)
    assert "IKEv2.OnDemandRules.0.Action" in {row["key"] for row in rows}


def test_a_profile_is_signed_with_an_identity(home: Path, tmp_path: Path) -> None:
    del home
    file, signed = tmp_path / "home.mobileconfig", tmp_path / "signed.mobileconfig"
    run("identity", "create", "home", "--organization", "Test School")
    run("profile", "create", file, "Home")
    assert "no settings" in run("profile", "sign", file, signed, "--identity", "home", code=1).stderr
    assert not signed.exists()
    run("profile", "add", file, "passcode", "minLength=6")
    run("profile", "sign", file, signed, "--identity", "home")
    content = signed.read_bytes()
    assert file.read_bytes() in content
    (certificate,) = pkcs7.load_der_pkcs7_certificates(content)
    assert "Test School" in certificate.subject.rfc4514_string()
    assert b"PRIVATE KEY" not in content
    assert is_private(signed)
    assert "already exists" in run("profile", "sign", file, signed, "--identity", "home", code=1).stderr
    again = run("profile", "sign", signed, tmp_path / "twice.mobileconfig", "--identity", "home", code=1)
    assert "signed" in again.stderr


def test_settings_move_between_profiles_and_files(home: Path, tmp_path: Path) -> None:
    del home
    first, second, plist = tmp_path / "a.mobileconfig", tmp_path / "b.mobileconfig", tmp_path / "wifi.plist"
    run("profile", "create", first, "A")
    run("profile", "create", second, "B")
    run("profile", "add", first, "passcode", "minLength=6")
    run("profile", "add", first, "wi-fi", "SSID_STR=Garden", "Password", stdin="long password\n")
    assert "1" in run("profile", "import", second, first, 2).stderr
    assert [item["SSID_STR"] for item in plistlib.loads(second.read_bytes())["PayloadContent"]] == ["Garden"]
    run("profile", "export", first, 2, plist)
    assert is_private(plist)
    assert "already exists" in run("profile", "export", first, 2, plist, code=1).stderr
    run("profile", "import", second, plist)
    plain = tmp_path / "plain.json"
    plain.write_text('{"minLength": 8}')
    assert "--kind" in run("profile", "import", second, plain, code=1).stderr
    run("profile", "import", second, plain, "--kind", "passcode")
    named = tmp_path / "com.apple.webClip.managed.plist"
    named.write_bytes(plistlib.dumps({"Label": "Help", "URL": "https://example.com"}))
    run("profile", "import", second, named)
    assert "no settings with number 9" in run("profile", "import", second, first, 9, code=1).stderr
    kinds = [row["kind"] for row in json.loads(run("--json", "profile", "show", second).stdout)]
    assert kinds == ["general", "wi-fi", "wi-fi", "passcode", "web-clip"]


def test_a_profile_is_duplicated_renewed_and_checked_for_a_version(home: Path, tmp_path: Path) -> None:
    del home
    file = tmp_path / "home.mobileconfig"
    run("profile", "create", file, "Home")
    assert "no settings" in run("profile", "check", file, code=1).stdout
    run("profile", "add", file, "wi-fi", "SSID_STR=Garden", "DisableAssociationMACRandomization=true")
    run("profile", "duplicate", file, 1)
    before = plistlib.loads(file.read_bytes())
    run("profile", "renew", file)
    after = plistlib.loads(file.read_bytes())
    assert len(after["PayloadContent"]) == 2
    assert after["PayloadIdentifier"] != before["PayloadIdentifier"]
    assert "No problems" in run("profile", "check", file).stderr
    assert "No problems" in run("profile", "check", file, "--from-ios", "14", "--to-ios", "18").stderr
    old = run("profile", "check", file, "--from-ios", "13", code=1)
    assert "iOS 14.0 or later" in old.stdout
    assert "version" in run("profile", "check", file, "--from-ios", "new", code=1).stderr


def test_a_profile_is_signed_with_a_certificate_file(home: Path, tmp_path: Path) -> None:
    del home
    file, bundle, signed = tmp_path / "home.mobileconfig", tmp_path / "company.p12", tmp_path / "signed.mobileconfig"
    made, phrase = signer(), "a long phrase"
    encryption = BestAvailableEncryption(phrase.encode())
    bundle.write_bytes(pkcs12.serialize_key_and_certificates(b"x", made.key, made.certificate, None, encryption))
    run("profile", "create", file, "Home")
    run("profile", "add", file, "passcode", "minLength=6")
    command = ("profile", "sign", file, signed, "--certificate", bundle)
    assert "password is wrong" in run(*command, stdin="wrong\n", code=1).stderr
    assert not signed.exists()
    result = run(*command, stdin=f"{phrase}\n")
    assert "Test Signer" in result.stderr
    assert phrase not in result.stdout + result.stderr
    assert pkcs7.load_der_pkcs7_certificates(signed.read_bytes()) == [made.certificate]
    assert is_private(signed)
    both = run(*command, "--identity", "home", code=2)
    assert "not allowed with" in both.stderr
    assert "--certificate" in run("profile", "sign", file, signed, "--identity", "a", "--key", bundle, code=1).stderr


def test_a_signed_profile_is_read_and_changed_in_an_unsigned_copy(iphone: SimulatedIPhone, tmp_path: Path) -> None:
    file, signed, copy = (tmp_path / f"{name}.mobileconfig" for name in ("home", "signed", "copy"))
    run("identity", "create", "home", "--organization", "Home")
    run("profile", "create", file, "Home")
    run("profile", "add", file, "passcode", "minLength=6")
    run("profile", "add", file, "wi-fi", "SSID_STR=Garden", "Password", stdin="long password\n")
    run("profile", "sign", file, signed, "--identity", "home")
    content = signed.read_bytes()

    shown = run("--json", "profile", "show", signed)
    assert [row["kind"] for row in json.loads(shown.stdout)] == ["general", "passcode", "wi-fi"]
    assert "long password" not in shown.stdout
    assert "signature was not checked" in shown.stderr
    checked = run("profile", "check", signed)
    assert "signature was not checked" in checked.stderr
    assert "No problems" in checked.stderr
    run("profile", "export", signed, 1, tmp_path / "passcode.plist")
    assert plistlib.loads((tmp_path / "passcode.plist").read_bytes())["minLength"] == 6
    other = tmp_path / "other.mobileconfig"
    run("profile", "create", other, "Other")
    assert "signature was not checked" in run("profile", "import", other, signed, 1).stderr
    assert plistlib.loads(other.read_bytes())["PayloadContent"][0]["minLength"] == 6

    for command in (
        ("add", signed, "wi-fi", "SSID_STR=Garden"),
        ("edit", signed, 1, "minLength=8"),
        ("drop", signed, 1),
        ("duplicate", signed, 2),
        ("renew", signed),
        ("import", signed, other),
    ):
        assert "profile unsign" in run("profile", *command, code=1).stderr
    assert "signed" in run("profile", "sign", signed, copy, "--identity", "home", code=1).stderr
    assert signed.read_bytes() == content

    result = run("profile", "unsign", signed, copy)
    assert "signature was not checked" in result.stderr
    assert copy.read_bytes() == file.read_bytes()
    assert is_private(copy)
    assert "already exists" in run("profile", "unsign", signed, copy, code=1).stderr
    run("profile", "edit", copy, 1, "minLength=8")
    again = tmp_path / "again.mobileconfig"
    run("profile", "sign", copy, again, "--identity", "home")
    assert "minLength" in run("profile", "show", again).stdout
    run("profile", "install", copy)
    (installed,) = iphone.profiles.values()
    assert installed["PayloadContent"][0]["minLength"] == 8


def test_only_a_signed_profile_loses_its_signature(home: Path, tmp_path: Path) -> None:
    del home
    file, other, output = (tmp_path / f"{name}.mobileconfig" for name in ("home", "other", "output"))
    run("profile", "create", file, "Home")
    assert "not signed" in run("profile", "unsign", file, output, code=1).stderr
    other.write_bytes(sign(b"hello"))
    assert "not a configuration profile" in run("profile", "unsign", other, output, code=1).stderr
    other.write_bytes(sign(file.read_bytes())[:-1])
    assert "damaged" in run("profile", "unsign", other, output, code=1).stderr
    assert not output.exists()

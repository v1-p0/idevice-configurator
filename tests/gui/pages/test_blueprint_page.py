# ABOUTME: Drives the page for blueprints and the profile editor in the real window, against the simulated iPhone.
# ABOUTME: Native file dialogs cannot be clicked, so those tests call the slot that the dialog calls.
import plistlib
from pathlib import Path
from typing import Any

import pytest
from certificates import certificate, sign, signer
from commands import run
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs7, pkcs12
from driver import Driver, drop, shows, visible_texts, wait_until
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPointF, QUrl
from PySide6.QtGui import QGuiApplication
from simulator import SimulatedIPhone, SimulatedUsbmuxd
from system import is_private

from idevice_configurator import blueprints, editor, profiles
from idevice_configurator import payloads as payload_kinds
from idevice_configurator.gui.window import Window

PNG = b"\x89PNG\r\n\x1a\npicture"


@pytest.fixture
def page(driver: Driver) -> Driver:
    """The page with an empty blueprint."""
    driver.open("Blueprints")
    driver.wait_idle()
    driver.click("newBlueprint")
    driver.fill("blueprintName", "class")
    driver.click("blueprintDialogAccept")
    wait_until(lambda: blueprints.names() == ["class"], "the blueprint")
    return driver


def start_profile(driver: Driver, name: str = "Home") -> None:
    driver.click("newProfile")
    driver.fill("profileName", name)
    driver.click("profileNameDialogAccept")
    wait_until(lambda: driver.item("addSettings").isVisible(), "the editor")


def add_settings(driver: Driver, window: Window, kind: str) -> None:
    window.editor.addPart(kind)
    wait_until(lambda: window.editor.property("kind") == kind, "the settings")


def find(driver: Driver, key: str) -> str:
    """Search for a field and go to it, because the list creates only the rows in its view. Returns its control."""
    driver.fill("fieldSearch", key.rpartition(".")[2])
    driver.click(f"result-{key}")
    wait_until(lambda: driver.text("fieldSearch") == "", "the end of the search")
    return f"field-{key}"


def save(driver: Driver) -> None:
    driver.click("profileEditorAccept")
    wait_until(lambda: not driver.item("addSettings").isVisible(), "the end of the editor")


def payloads(name: str = "Home.mobileconfig") -> list[dict[str, Any]]:
    return plistlib.loads(blueprints.find("class", name).path.read_bytes())["PayloadContent"]


def test_a_profile_is_created_in_the_editor_and_applied(page: Driver, window: Window, iphone: SimulatedIPhone) -> None:
    start_profile(page)
    assert blueprints.items("class") == []
    add_settings(page, window, "wi-fi")
    wait_until(lambda: "nothing is set" in page.text("editorProblems"), "the missing value")
    page.fill("field-SSID_STR", "Garden & <Home>")
    page.fill(find(page, "Password"), "long password")
    wait_until(lambda: page.text("editorProblems") == "", "a complete profile")
    save(page)
    assert payloads()[0]["SSID_STR"] == "Garden & <Home>"
    page.click("applyBlueprint")
    assert iphone.profiles == {}
    page.confirm()
    wait_until(lambda: "approve" in page.text("message"), "the end of the work")
    (installed,) = iphone.profiles.values()
    assert installed["PayloadContent"][0]["Password"] == "long password"


def test_a_saved_profile_is_edited_again(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "passcode")
    page.fill(find(page, "minLength"), "6")
    page.click(find(page, "requireAlphanumeric"))
    save(page)
    page.click("edit-Home.mobileconfig")
    wait_until(lambda: page.item("addSettings").isVisible(), "the editor")
    page.click("part-1")
    wait_until(lambda: page.text(find(page, "minLength")) == "6", "the saved value")
    assert page.item(find(page, "requireAlphanumeric")).property("checked")
    page.fill(find(page, "minLength"), "8")
    page.click(find(page, "requireAlphanumeric"))
    save(page)
    (payload,) = payloads()
    assert payload["minLength"] == 8
    assert not payload.get("requireAlphanumeric")


def test_a_wrong_value_is_explained_and_cannot_be_saved(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "passcode")
    page.fill(find(page, "minLength"), "99")
    wait_until(lambda: "0 to 16" in page.text("problem-minLength"), "the reason")
    assert not page.item("profileEditorAccept").property("enabled")
    page.click("part-0")
    page.click("group-section:Name and description")
    wait_until(lambda: page.text("field-PayloadDisplayName") == "Home", "the general settings")
    assert "Passcode: Minimum passcode length: write a number, 0 to 16." in page.text("editorProblems")
    page.click("part-1")
    wait_until(lambda: page.text(find(page, "minLength")) == "99", "the text that the user typed")
    page.fill(find(page, "minLength"), "9")
    wait_until(lambda: page.item("profileEditorAccept").property("enabled"), "the button")


def choose(driver: Driver, name: str, index: int) -> None:
    QMetaObject.invokeMethod(driver.item(name), "activated", Q_ARG(int, index))


def test_settings_are_chosen_from_all_kinds(page: Driver, window: Window) -> None:
    start_profile(page)
    page.click("addSettings")
    page.fill("kindSearch", "encrypted dns")
    page.fill("kindSearch", "DNS settings")
    page.click("kind-dns-settings")
    page.click("kindDialogAccept")
    wait_until(lambda: window.editor.property("kind") == "dns-settings", "the settings")
    choose(page, "field-DNSSettings.DNSProtocol", 2)
    wait_until(lambda: "Server name is missing" in page.text("editorProblems"), "the needed value")
    page.fill("field-DNSSettings.ServerName", "dns.example.com")
    page.fill("field-DNSSettings.ServerAddresses", "192.0.2.1\n2001:db8::1")
    save(page)
    assert payloads()[0]["DNSSettings"] == {
        "DNSProtocol": "TLS",
        "ServerName": "dns.example.com",
        "ServerAddresses": ["192.0.2.1", "2001:db8::1"],
    }


def test_each_kind_opens_and_shows_all_its_fields(page: Driver, window: Window) -> None:
    """A Qt warning fails the test, so this finds a control that cannot show a field."""
    start_profile(page)
    for item in window.editor.property("kinds"):
        add_settings(page, window, item["kind"])
        for _ in range(3):
            for row in window.editor.property("rows"):
                if row["type"] == "group" and not row["open"]:
                    window.editor.toggle(row["path"])
                if row.get("list") and not row["used"]:
                    window.editor.addEntry(row["path"])
        page.root.grabWindow()
        window.editor.dropPart()
    assert len(window.editor.property("parts")) == 1


def test_entries_are_added_moved_and_removed(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "home-screen-layout")
    page.click("addEntry-Pages")
    page.click("addEntry-Pages.0")
    page.fill(find(page, "Pages.0.0.BundleID"), "com.example.a")
    window.editor.addEntry("Pages.0")
    window.editor.setText("Pages.0.1.BundleID", "com.example.b")
    window.editor.raiseEntry("Pages.0.1")
    window.editor.addEntry("Pages.0")
    window.editor.removeEntry("Pages.0.2")
    save(page)
    assert [icon["BundleID"] for icon in payloads()[0]["Pages"][0]] == ["com.example.b", "com.example.a"]


def test_a_certificate_and_several_choices_are_selected(page: Driver, window: Window, tmp_path: Path) -> None:
    file = tmp_path / "authority.pem"
    file.write_bytes(certificate().public_bytes(serialization.Encoding.PEM))
    start_profile(page)
    add_settings(page, window, "certificate-root")
    window.editor.setFile("PayloadContent", QUrl.fromLocalFile(file))
    add_settings(page, window, "wi-fi")
    page.fill("field-SSID_STR", "Office")
    find(page, "EAPClientConfiguration.AcceptEAPTypes")
    page.click("option-EAPClientConfiguration.AcceptEAPTypes-0")
    find(page, "EAPClientConfiguration.PayloadCertificateAnchorUUID")
    page.click("option-EAPClientConfiguration.PayloadCertificateAnchorUUID-0")
    save(page)
    authority, wifi = payloads()
    assert authority["PayloadCertificateFileName"] == "authority.pem"
    assert wifi["EAPClientConfiguration"] == {
        "AcceptEAPTypes": [13],
        "PayloadCertificateAnchorUUID": [authority["PayloadUUID"]],
    }


def test_the_first_keys_go_into_a_dialog_that_still_opens(page: Driver) -> None:
    page.click("newProfile")
    page.type_at_once("profileNameDialog", "home")
    assert page.text("profileName") == "home"
    page.click("profileNameDialogAccept")
    page.click("addSettings")
    page.type_at_once("kindDialog", "wifi")
    assert page.text("kindSearch") == "wifi"


def test_another_payload_type_is_edited_as_text(page: Driver) -> None:
    start_profile(page)
    page.click("addSettings")
    page.fill("kindSearch", "com.example.other")
    page.click("kind-com.example.other")
    page.click("kindDialogAccept")
    page.click("editRaw")
    page.fill("rawText", "<dict><key>Port</key>")
    page.click("rawDialogAccept")
    wait_until(lambda: "not a property list" in page.text("rawProblem"), "the reason")
    page.fill("rawText", "<dict><key>Port</key><integer>1</integer></dict>")
    page.click("rawDialogAccept")
    wait_until(lambda: page.text("editorProblems") == "", "the settings")
    save(page)
    assert payloads()[0]["Port"] == 1


def test_restrictions_are_searched_and_removed_again(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "restrictions")
    page.click(find(page, "allowCamera"))
    page.click(find(page, "forceEncryptedBackup"))
    add_settings(page, window, "passcode")
    page.click("dropSettings")
    wait_until(lambda: len(window.editor.property("parts")) == 2, "the removal")
    save(page)
    (payload,) = payloads()
    assert payload["allowCamera"] is False
    assert payload["forceEncryptedBackup"] is True
    assert "allowSafari" not in payload


def test_only_the_fields_with_a_value_are_shown(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "restrictions")
    sections = [row["path"] for row in window.editor.property("rows") if row["type"] == "group"]
    for section in sections:
        window.editor.toggle(section)
    # The restrictions, and the 4 keys that all payloads have. Those are not settings, so they do not count as set.
    assert len(window.editor.property("rows")) == len(sections) + 176 + 4
    page.click("onlySet")
    wait_until(lambda: window.editor.property("rows") == [], "no fields")
    window.editor.setChecked("allowCamera", False)
    window.editor.setOnlySet(True)
    assert [row["path"] for row in window.editor.property("rows")] == ["section:Apps and App Store", "allowCamera"]


def test_the_restrictions_are_in_sections_that_count_their_values(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "restrictions")
    assert "allowSafari" not in [row["path"] for row in window.editor.property("rows")]
    page.click("group-section:Safari")
    page.click("field-allowSafari")
    page.click("field-allowSafariHistoryClearing")
    wait_until(lambda: "2 set" in page.text("group-section:Safari"), "the number of values")
    page.click("group-section:Safari")
    wait_until(
        lambda: "allowSafari" not in [row["path"] for row in window.editor.property("rows")], "the closed section"
    )
    assert "set" not in page.text("group-section:Apps and App Store")


def shown_paths(window: Window) -> list[str]:
    return [row["path"] for row in window.editor.property("rows")]


def test_a_section_can_be_closed_while_only_values_are_shown(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "restrictions")
    window.editor.setChecked("allowCamera", False)
    window.editor.setChecked("allowSafari", False)
    page.click("onlySet")
    both = ["section:Apps and App Store", "allowCamera", "section:Safari", "allowSafari"]
    wait_until(lambda: shown_paths(window) == both, "all the fields with a value")
    page.click("group-section:Apps and App Store")
    wait_until(lambda: shown_paths(window) == [both[0], *both[2:]], "the closed section")
    page.click("group-section:Apps and App Store")
    wait_until(lambda: shown_paths(window) == both, "the open section")
    # The filter does not change what is open without it.
    page.click("onlySet")
    wait_until(lambda: "section:Classroom" in shown_paths(window), "all the sections")
    assert "allowCamera" not in shown_paths(window)


def test_the_filter_stays_on_in_other_settings(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "passcode")
    window.editor.setText("minLength", "6")
    add_settings(page, window, "restrictions")
    window.editor.setChecked("allowCamera", False)
    page.click("part-1")
    page.click("onlySet")
    page.click("part-2")
    wait_until(lambda: shown_paths(window) == ["section:Apps and App Store", "allowCamera"], "the filtered fields")
    assert page.item("onlySet").property("checked")
    # The search leads to a field without a value, and the filter would hide it.
    page.item(find(page, "allowSafari"))
    assert not page.item("onlySet").property("checked")
    page.click("onlySet")
    # Settings that are not in the profile yet have no values.
    add_settings(page, window, "wi-fi")
    assert "SSID_STR" in shown_paths(window)
    assert not page.item("onlySet").property("checked")
    page.click("part-2")
    page.click("onlySet")
    save(page)
    page.click("edit-Home.mobileconfig")
    wait_until(lambda: page.item("addSettings").isVisible(), "the editor")
    assert not page.item("onlySet").property("checked")


def test_the_filter_starts_at_the_first_field(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "restrictions")
    for field in payload_kinds.kinds()["restrictions"].fields:
        if field.type == "switch":
            window.editor.setChecked(field.key, not field.default)
    for section in shown_paths(window)[:6]:
        window.editor.toggle(section)
    fields = page.item("fields")
    fields.setProperty("contentY", 2500)
    page.root.grabWindow()
    page.click("onlySet")
    wait_until(lambda: len(shown_paths(window)) > 100, "all the fields with a value")
    page.root.grabWindow()
    assert fields.property("contentY") == fields.property("originY")


def test_keys_that_the_tool_does_not_know_are_shown(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "restrictions")
    assert "section:Other keys" not in shown_paths(window)
    text = "<dict><key>allowOther</key><false/><key>OtherPassword</key><string>long phrase</string></dict>"
    assert window.editor.setRaw(text) == ""
    page.click("onlySet")
    wait_until(
        lambda: shown_paths(window) == ["section:Other keys", "unknown:allowOther", "unknown:OtherPassword"],
        "the keys",
    )
    wait_until(shows(page, "allowOther"), "the name of the key")
    texts = " ".join(visible_texts(page.root.contentItem()))
    assert "Value: False" in texts
    assert "long phrase" not in texts
    save(page)
    assert payloads()[0]["allowOther"] is False


def test_the_name_and_identifier_are_in_a_closed_section(page: Driver, window: Window) -> None:
    keys = {"PayloadIdentifier", "PayloadDescription", "PayloadDisplayName", "PayloadOrganization"}

    def shown() -> set[str]:
        return {row["path"] for row in window.editor.property("rows")} & keys

    start_profile(page)
    assert shown() == set()
    # The editor writes an identifier itself, so a number of values would only raise questions.
    assert "set" not in page.text("group-section:Name and description")
    page.click("group-section:Name and description")
    wait_until(lambda: shown() == keys, "the open section")
    for kind in ("passcode", "restrictions"):
        add_settings(page, window, kind)
        assert shown() == set()
        # The section is the last one, so it can be outside the view.
        assert window.editor.property("rows")[-1]["path"] == "section:Name and description"
        window.editor.toggle("section:Name and description")
        assert shown() == keys
    assert page.text(find(page, "PayloadDisplayName")) == "Restrictions"


def test_the_search_goes_to_a_setting_that_the_profile_does_not_have(page: Driver, window: Window) -> None:
    start_profile(page)
    page.fill("fieldSearch", "safari pop")
    page.item("result-safariAllowPopups")
    assert any("Not in the profile" in text for text in visible_texts(page.root.contentItem()))
    page.click("result-safariAllowPopups")
    wait_until(lambda: window.editor.property("kind") == "restrictions", "the settings")
    assert page.text("fieldSearch") == ""
    page.click("field-safariAllowPopups")
    page.fill("fieldSearch", "safari pop")
    page.item("result-safariAllowPopups")
    assert not any("Not in the profile" in text for text in visible_texts(page.root.contentItem()))
    page.fill("fieldSearch", "no such setting")
    wait_until(shows(page, "No setting matches."), "the hint")
    page.fill("fieldSearch", "web clip")
    page.click("part-0")
    wait_until(lambda: page.text("fieldSearch") == "", "the end of the search")
    save(page)
    (payload,) = payloads()
    assert payload["PayloadType"] == "com.apple.applicationaccess"
    assert payload["safariAllowPopups"] is False


def test_a_search_adds_nothing_if_the_user_cancels(page: Driver) -> None:
    start_profile(page)
    save(page)
    before = blueprints.find("class", "Home.mobileconfig").path.read_bytes()
    page.click("edit-Home.mobileconfig")
    wait_until(lambda: page.item("addSettings").isVisible(), "the editor")
    find(page, "allowCamera")
    page.click("profileEditorCancel")
    wait_until(lambda: not page.item("addSettings").isVisible(), "the end of the editor")
    assert blueprints.find("class", "Home.mobileconfig").path.read_bytes() == before


def test_the_kinds_of_settings_are_in_groups(page: Driver) -> None:
    start_profile(page)
    page.click("addSettings")
    wait_until(shows(page, "Security and passcode"), "the first group")
    page.fill("kindSearch", "mail")
    wait_until(shows(page, "Accounts"), "the group of the result")
    assert "Certificates" not in visible_texts(page.root.contentItem())


def test_the_editor_grows_with_the_window(page: Driver, window: Window) -> None:
    start_profile(page)
    accept = page.item("profileEditorAccept")

    def corner() -> QPointF:
        return accept.mapToScene(QPointF(accept.width(), accept.height()))

    for width, height in ((1000, 800), (1500, 1000)):
        page.root.setWidth(width)
        page.root.setHeight(height)
        wait_until(
            lambda width=width, height=height: (
                width - 100 < corner().x() < width and height - 100 < corner().y() < height
            ),
            "the editor to fill the window",
        )


def test_the_editor_fits_in_the_smallest_window(page: Driver, window: Window) -> None:
    page.root.setWidth(page.root.minimumWidth())
    page.root.setHeight(page.root.minimumHeight())
    start_profile(page)
    add_settings(page, window, "mail")

    def inside() -> bool:
        window_area = page.root.contentItem().boundingRect()
        corners = [page.item("part-0").mapToScene(QPointF(0, 0))]
        accept = page.item("profileEditorAccept")
        corners.append(accept.mapToScene(QPointF(accept.width(), accept.height())))
        return all(window_area.contains(corner) for corner in corners)

    wait_until(inside, "the editor to be in the window")


def test_cancel_changes_nothing(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "passcode")
    page.click("profileEditorCancel")
    wait_until(lambda: not page.item("addSettings").isVisible(), "the end of the editor")
    assert blueprints.items("class") == []


def test_files_are_added_and_removed(page: Driver, window: Window, iphone: SimulatedIPhone, tmp_path: Path) -> None:
    picture, signed = tmp_path / "photo.png", tmp_path / "signed.mobileconfig"
    picture.write_bytes(PNG)
    signed.write_bytes(b"\x30\x82\x01\x00signed")
    window.blueprints.addFiles([QUrl.fromLocalFile(picture), QUrl.fromLocalFile(signed)])
    wait_until(shows(page, "wallpaper.png"), "the files")
    page.wait_idle()
    page.click("edit-signed.mobileconfig")
    wait_until(lambda: "signed" in page.text("message"), "the reason")
    page.click("addHomeScreen")
    wait_until(shows(page, "home-screen.plist"), "the layout")
    assert plistlib.loads(blueprints.find("class", "home-screen.plist").path.read_bytes()) == iphone.home_screen
    page.wait_idle()
    page.click("remove-wallpaper.png")
    page.confirm()
    wait_until(lambda: len(blueprints.items("class")) == 2, "the removal")
    page.click("deleteBlueprint")
    page.confirm()
    wait_until(lambda: blueprints.names() == [], "the removal of the blueprint")


def test_a_copy_of_a_profile_is_saved_for_other_programs(page: Driver, window: Window, home: Path) -> None:
    start_profile(page)
    add_settings(page, window, "passcode")
    save(page)
    page.click("export-Home.mobileconfig")
    wait_until(lambda: "Saved" in page.text("message"), "the copy")
    (copy,) = (home / "iPhone Exports").glob("Home *.mobileconfig")
    assert copy.read_bytes() == blueprints.find("class", "Home.mobileconfig").path.read_bytes()
    assert is_private(copy)


def test_a_signed_copy_is_saved_with_the_selected_identity(page: Driver, window: Window, home: Path) -> None:
    start_profile(page)
    add_settings(page, window, "passcode")
    save(page)
    window.manage.createIdentity("home", "Home")
    page.click("sign-Home.mobileconfig")
    assert not page.item("signPassword").isVisible()
    page.click("signDialogAccept")
    wait_until(lambda: "Saved" in page.text("message"), "the copy")
    (copy,) = (home / "iPhone Exports").glob("Home signed *.mobileconfig")
    assert blueprints.find("class", "Home.mobileconfig").path.read_bytes() in copy.read_bytes()


def test_it_is_applied_to_all_devices(
    page: Driver, window: Window, iphone: SimulatedIPhone, usbmuxd: SimulatedUsbmuxd, tmp_path: Path
) -> None:
    second = SimulatedIPhone(tmp_path, "00008110-0000000000000002")
    usbmuxd.devices.append(second)
    wait_until(lambda: page.item("applyToAll").isVisible(), "the second device")
    page.wait_idle()
    window.manage.createIdentity("home", "Home")
    for device in (iphone, second):
        run("--udid", device.udid, "supervise", "--identity", "home")
    file = tmp_path / "camera.mobileconfig"
    file.write_bytes(profiles.restrictions(["allowCamera"], []))
    blueprints.add("class", file)
    window.blueprints.select("class")
    page.click("applyToAll")
    page.confirm()
    wait_until(lambda: "2 devices" in page.text("message"), "the end of the work")
    assert set(iphone.profiles) == set(second.profiles) == {"idevice-configurator.restrictions"}
    assert iphone.prompted_installs == second.prompted_installs == 0


def test_the_buttons_of_a_file_fit_in_the_smallest_window(page: Driver, window: Window) -> None:
    start_profile(page, "Settings for all the devices of the school")
    add_settings(page, window, "passcode")
    save(page)
    window.manage.createIdentity("home", "Home")
    page.root.setWidth(page.root.minimumWidth())
    (file,) = blueprints.items("class")
    buttons = [page.item(f"{action}-{file.path.name}") for action in ("edit", "export", "sign", "remove")]
    wait_until(lambda: all(button.isVisible() for button in buttons), "the buttons")
    row = buttons[0].parentItem()
    wait_until(lambda: row.width() < page.root.minimumWidth(), "the layout")
    for button in buttons:
        assert button.width() >= button.implicitWidth()
        assert button.x() + button.width() <= row.width()
    assert buttons[0].x() >= 150, "The name of the file has no space."


def use_menu(driver: Driver, name: str) -> None:
    driver.click("moreActions")
    driver.click(name)


def test_settings_are_copied_pasted_duplicated_and_exported(page: Driver, window: Window, home: Path) -> None:
    start_profile(page)
    add_settings(page, window, "wi-fi")
    page.fill("field-SSID_STR", "Garden")
    use_menu(page, "copySettings")
    use_menu(page, "pasteSettings")
    wait_until(lambda: len(window.editor.property("parts")) == 3, "the copy")
    use_menu(page, "duplicateSettings")
    wait_until(lambda: len(window.editor.property("parts")) == 4, "the second copy")
    use_menu(page, "exportSettings")
    (exported,) = (home / "iPhone Exports").glob("Wi-Fi *.plist")
    assert plistlib.loads(exported.read_bytes())["SSID_STR"] == "Garden"
    window.editor.importFiles([QUrl.fromLocalFile(exported)])
    assert len(window.editor.property("parts")) == 5
    use_menu(page, "renewIdentifiers")
    save(page)
    assert [item["SSID_STR"] for item in payloads()] == ["Garden"] * 4
    assert len({item["PayloadUUID"] for item in payloads()}) == 4


def test_a_paste_without_settings_is_explained_in_the_editor(page: Driver, window: Window) -> None:
    start_profile(page)
    QGuiApplication.clipboard().setText("hello")
    use_menu(page, "pasteSettings")
    wait_until(lambda: "no settings" in page.text("editorProblems").casefold(), "the reason")
    assert len(window.editor.property("parts")) == 1


def test_the_profile_is_checked_for_versions_of_ios(page: Driver, window: Window) -> None:
    start_profile(page)
    add_settings(page, window, "wi-fi")
    page.fill("field-SSID_STR", "Garden")
    page.click(find(page, "DisableAssociationMACRandomization"))
    wait_until(lambda: page.text("editorProblems") == "", "no problem")
    page.fill("oldestIos", "13")
    wait_until(lambda: "iOS 14.0 or later" in page.text("editorProblems"), "the problem")
    page.fill("oldestIos", "x")
    wait_until(lambda: "version" in page.text("editorProblems"), "the reason")
    page.fill("oldestIos", "15")
    page.fill("newestIos", "18")
    wait_until(lambda: page.text("editorProblems") == "", "no problem")


def test_a_signed_copy_is_saved_with_a_certificate_file(
    page: Driver, window: Window, home: Path, tmp_path: Path
) -> None:
    made, bundle = signer(), tmp_path / "company.p12"
    encryption = serialization.BestAvailableEncryption(b"a long phrase")
    bundle.write_bytes(pkcs12.serialize_key_and_certificates(b"x", made.key, made.certificate, None, encryption))
    start_profile(page)
    add_settings(page, window, "passcode")
    save(page)
    page.click("sign-Home.mobileconfig")
    wait_until(lambda: page.item("signPassword").isVisible(), "the fields for a file")
    assert not page.item("signDialogAccept").property("enabled")
    dialog = page.root.findChild(QObject, "signDialog")
    assert dialog is not None
    dialog.setProperty("certificate", QUrl.fromLocalFile(bundle))
    page.fill("signPassword", "wrong")
    page.click("signDialogAccept")
    wait_until(lambda: "password is wrong" in page.text("signProblem"), "the reason")
    page.fill("signPassword", "a long phrase")
    page.click("signDialogAccept")
    wait_until(lambda: "Saved" in page.text("message"), "the copy")
    (copy,) = (home / "iPhone Exports").glob("Home signed *.mobileconfig")
    assert pkcs7.load_der_pkcs7_certificates(copy.read_bytes()) == [made.certificate]
    wait_until(lambda: page.text("signPassword") == "", "the end of the dialog, which forgets the password")


def test_a_signed_profile_is_edited_and_loses_its_signature(page: Driver, window: Window, tmp_path: Path) -> None:
    profile = editor.Profile.create("Home")
    profile.set(profile.add("passcode"), "minLength", "6")
    file, content = tmp_path / "Home.mobileconfig", sign(profile.dump())
    file.write_bytes(content)
    window.blueprints.addFiles([QUrl.fromLocalFile(file)])
    wait_until(shows(page, "Home.mobileconfig"), "the file")
    page.wait_idle()

    page.click("edit-Home.mobileconfig")
    wait_until(lambda: page.item("addSettings").isVisible(), "the editor")
    assert "If you save it, the signature is removed" in page.text("editorProblems")
    page.click("profileEditorCancel")
    wait_until(lambda: not page.item("addSettings").isVisible(), "the end of the editor")
    assert blueprints.find("class", "Home.mobileconfig").path.read_bytes() == content

    page.click("edit-Home.mobileconfig")
    wait_until(lambda: page.item("addSettings").isVisible(), "the editor")
    window.editor.selectPart(1)
    page.fill(find(page, "minLength"), "8")
    add_settings(page, window, "restrictions")
    assert "signature is removed" in page.text("editorProblems")
    save(page)
    assert payloads()[0]["minLength"] == 8
    assert len(blueprints.items("class")) == 1
    assert file.read_bytes() == content

    page.click("edit-Home.mobileconfig")
    wait_until(lambda: page.item("addSettings").isVisible(), "the editor")
    assert "signature" not in page.text("editorProblems")


def other_profile(folder: Path) -> Path:
    other = editor.Profile.create("Other")
    other.set(other.add("wi-fi"), "SSID_STR", "Garden")
    other.set(other.add("passcode"), "minLength", "6")
    other.set(other.add("web-clip"), "Label", "Help")
    path = folder / "other.mobileconfig"
    path.write_bytes(other.dump())
    return path


def test_some_settings_of_another_profile_are_imported(page: Driver, window: Window, tmp_path: Path) -> None:
    start_profile(page)
    window.editor.importFiles([QUrl.fromLocalFile(other_profile(tmp_path))])
    page.click("candidate-0")
    page.click("importChoiceAccept")
    wait_until(lambda: len(window.editor.property("parts")) == 3, "the settings")
    assert [part["title"] for part in window.editor.property("parts")[1:]] == ["Passcode", "Web Clip"]


def test_files_are_dropped_on_the_blueprint_and_on_the_editor(page: Driver, window: Window, tmp_path: Path) -> None:
    picture = tmp_path / "photo.png"
    picture.write_bytes(PNG)
    drop(page, "blueprintFiles", picture)
    wait_until(lambda: [item.path.name for item in blueprints.items("class")] == ["wallpaper.png"], "the picture")
    page.wait_idle()
    start_profile(page)
    drop(page, "addSettings", other_profile(tmp_path))
    page.click("importChoiceAccept")
    wait_until(lambda: len(window.editor.property("parts")) == 4, "the settings")
    # The dialog covers the page, so the page does not get the file too.
    assert len(blueprints.items("class")) == 1

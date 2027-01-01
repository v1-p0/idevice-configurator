# ABOUTME: Unit tests of the converter for Apple's schema, and of the JSON file that it made.
# ABOUTME: The file must have each payload type and each restriction of iOS.
from typing import Any

import build_payload_schema as builder

from idevice_configurator import payloads, profiles
from idevice_configurator.payloads import Field

IOS = {"supportedOS": {"iOS": {"introduced": "9.0"}}}
NOT_IOS = {"supportedOS": {"iOS": {"introduced": "n/a"}}}


def convert(*keys: dict[str, Any]) -> list[dict[str, Any]]:
    document = {"title": "Test: One", "description": "d", "payload": {"payloadtype": "com.example", **IOS}}
    kind = builder.convert_kind({**document, "payloadkeys": list(keys)})
    assert kind is not None
    assert kind["name"] == "test-one"
    return kind["fields"]


def test_payloads_and_keys_of_other_systems_are_left_out() -> None:
    payload = {"payloadtype": "com.example", **NOT_IOS}
    assert builder.convert_kind({"title": "Mac", "description": "", "payload": payload}) is None
    fields = convert({"key": "A", "type": "<string>"}, {"key": "B", "type": "<string>", **NOT_IOS})
    assert [field["key"] for field in fields] == ["A"]


def test_types_limits_and_defaults_are_converted() -> None:
    number = {"key": "N", "type": "<integer>", "presence": "required", "range": {"min": 0, "max": 4}, "default": 0}
    number_field, secret, reference, wrong = convert(
        number,
        {"key": "SharedSecret", "type": "<string>"},
        {"key": "PayloadCertificateUUID", "type": "<string>"},
        {"key": "Odd", "type": "<boolean>", "default": "yes"},
    )
    assert number_field["type"] == "number"
    assert (number_field["minimum"], number_field["maximum"], number_field["default"]) == (0, 4, 0)
    assert number_field["required"]
    assert secret["type"] == "password"
    assert reference["type"] == "reference"
    assert "default" not in wrong


def test_groups_maps_and_lists_are_converted() -> None:
    text = {"key": "Host", "type": "<string>"}
    anything = {"key": "ANY", "type": "<any>"}
    group, mapping, free, items = convert(
        {"key": "Group", "type": "<dictionary>", "subkeys": [text]},
        {"key": "Headers", "type": "<dictionary>", "subkeys": [{"key": "ANY", "type": "<string>"}]},
        {"key": "Vendor", "type": "<dictionary>", "subkeys": [anything]},
        {"key": "Rules", "type": "<array>", "subkeys": [{"key": "Rule", "type": "<dictionary>", "subkeys": [text]}]},
    )
    assert (group["type"], group["fields"][0]["key"]) == ("group", "Host")
    assert (mapping["type"], free["type"]) == ("map", "plist")
    assert (items["type"], items["item"]["type"]) == ("list", "group")


def test_a_schema_that_refers_to_itself_ends() -> None:
    items: list[dict[str, Any]] = []
    items.append({"key": "Item", "type": "<dictionary>", "subkeys": [{"key": "Pages", "type": "<array>"}]})
    items[0]["subkeys"][0]["subkeys"] = items
    items[0]["subkeys"].append({"key": "Name", "type": "<string>"})
    (field,) = convert({"key": "Pages", "type": "<array>", "subkeys": items})
    folder = field["item"]["fields"][0]
    assert folder["item"]["fields"][-1]["key"] == "Name"


def test_a_key_without_a_title_gets_a_readable_label() -> None:
    assert builder.label("ProxyPACURL") == "Proxy PAC URL"
    assert builder.label("allowCamera") == "Allow camera"
    assert builder.label("Key Type") == "Key type"
    assert builder.label("URLs") == "URLs"
    assert builder.label("EnableIPv6") == "Enable IPv6"
    assert builder.label("AllowedTVs") == "Allowed TVs"
    assert builder.label("OAuthSignInURL") == "OAuth sign in URL"
    (field,) = convert({"key": "RemoteAddress", "title": "RemoteAddress", "type": "<string>"})
    assert field["label"] == "Remote address"
    assert builder.label("PermittedURLs") == "Permitted URLs"


def test_the_notes_name_the_limits_that_matter() -> None:
    assert payloads.notes(payloads.kinds()["global-http-proxy"]) == "Supervised devices."
    assert payloads.notes(payloads.kinds()["acme-certificate"]) == "iOS 16.0 or later."
    assert "management server" in payloads.notes(payloads.kinds()["dns-proxy"])


def count(fields: tuple[Field, ...]) -> int:
    return sum(1 + count(field.fields) + (count((field.item,)) if field.item else 0) for field in fields)


def test_the_file_has_all_of_apples_payload_types_and_keys() -> None:
    kinds = payloads.kinds()
    assert len(kinds) == 49
    assert {"wi-fi", "vpn", "home-screen-layout", "notifications", "web-content-filter", "scep"} <= kinds.keys()
    assert sum(count(kind.fields) for kind in kinds.values()) > 1000
    restrictions = {field.key for field in kinds["restrictions"].fields}
    assert len(restrictions) == 176
    assert {"allowCamera", "ratingRegion", "blockedAppBundleIDs"} <= restrictions
    assert restrictions >= profiles.DENY_KEYS | profiles.FORCE_KEYS


def test_ethernet_gets_the_keys_of_wifi_that_apple_only_refers_to() -> None:
    def document(title: str, payload_type: str, *keys: str) -> dict[str, Any]:
        fields = [{"key": key, "type": "<string>" if key != "ANY" else "<any>"} for key in keys]
        payload = {"payloadtype": payload_type, **IOS}
        return {"title": title, "description": "", "payload": payload, "payloadkeys": fields}

    built = builder.build(
        [
            document("Top Level", "TopLevel", "PayloadUUID", "PayloadDisplayName"),
            document("Common Payload Keys", "CommonPayloadKeys", "PayloadType", "PayloadDescription"),
            document("Ethernet", "com.apple.globalethernet.managed", "ANY"),
            document("Wi-Fi", "com.apple.wifi.managed", "SSID_STR", "EAPClientConfiguration", "ProxyServer"),
        ],
        "test",
    )
    ethernet = next(kind for kind in built["kinds"] if kind["name"] == "ethernet")
    assert [field["key"] for field in ethernet["fields"]] == ["EAPClientConfiguration", "ProxyServer"]
    assert [field["key"] for field in built["common"]] == ["PayloadDescription"]


def test_each_kind_has_fields_and_the_keys_that_all_payloads_have() -> None:
    common = {"PayloadIdentifier", "PayloadDisplayName", "PayloadDescription", "PayloadOrganization"}
    for kind in payloads.kinds().values():
        assert kind.fields, kind.name
        assert {field.key for field in kind.every} >= common, kind.name


def test_the_notes_name_a_key_that_needs_a_management_server() -> None:
    fields = {field.key: field for field in payloads.kinds()["restrictions"].fields}
    assert "management server" in payloads.notes(fields["allowedCameraRestrictionBundleIDs"])
    assert "management server" not in payloads.notes(fields["allowCamera"])

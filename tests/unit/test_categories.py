# ABOUTME: Unit tests for the groups of the kinds of settings, and for the sections of the restrictions.
# ABOUTME: An update of Apple's schema must not leave a kind or a field without a group.
from collections import Counter

from idevice_configurator import categories, payloads


def test_each_kind_is_in_exactly_one_group() -> None:
    grouped = Counter(name for names in categories.GROUPS.values() for name in names)
    assert set(grouped) == set(payloads.kinds())
    assert set(grouped.values()) == {1}


def test_each_restriction_is_in_exactly_one_section() -> None:
    placed = Counter(key for keys in categories.SECTIONS["restrictions"].values() for key in keys)
    assert set(placed) == {field.key for field in payloads.kinds()["restrictions"].fields}
    assert set(placed.values()) == {1}


def test_kinds_only_for_a_management_server_are_together() -> None:
    server = categories.GROUPS["Needs a management server"]
    assert {kind.name for kind in payloads.kinds().values() if kind.mdm_only} <= set(server)
    assert categories.group_of("wi-fi") == "Network and VPN"


def test_the_sections_of_a_kind_have_all_its_fields() -> None:
    restrictions, wifi = payloads.kinds()["restrictions"], payloads.kinds()["wi-fi"]
    sections = categories.sections(restrictions)
    assert sections.pop(categories.DETAILS) == restrictions.common
    assert {field.key for field in sections["Safari"]} >= {"allowSafari", "safariAcceptCookies"}
    assert sum(len(fields) for fields in sections.values()) == len(restrictions.fields)
    assert max(len(fields) for fields in sections.values()) < 30
    # Other kinds are short, or Apple gives their fields in a useful order.
    assert categories.sections(wifi) == {"": wifi.fields, categories.DETAILS: wifi.common}


def test_the_profile_itself_has_the_same_section_for_its_name() -> None:
    general = payloads.general()
    sections = categories.sections(general)
    common = {field.key for field in payloads.kinds()["wi-fi"].common}
    assert next(iter(sections)) == categories.DETAILS
    assert {field.key for field in sections[categories.DETAILS]} == common
    assert "PayloadRemovalDisallowed" in {field.key for field in sections[""]}
    assert sum(len(fields) for fields in sections.values()) == len(general.fields)

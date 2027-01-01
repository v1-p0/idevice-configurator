# ABOUTME: Unit tests for the search in all the settings: those in a profile, and those that it can get.
# ABOUTME: They cover what matches, the order of the results, and the place that each result leads to.
from idevice_configurator import profile_search
from idevice_configurator.editor import Profile
from idevice_configurator.profile_search import Result


def paths(results: list[Result]) -> list[tuple[int | None, str, str]]:
    return [(result.part, result.kind, result.path) for result in results]


def test_a_field_is_found_in_a_kind_that_the_profile_does_not_have() -> None:
    (result,) = profile_search.find(Profile.create("Home"), "allowCamera")
    assert (result.part, result.kind, result.path) == (None, "restrictions", "allowCamera")
    assert result.place.startswith("Restrictions › ")  # noqa: RUF001
    assert not result.used


def test_the_words_can_be_in_the_name_of_the_kind_or_the_section() -> None:
    profile = Profile.create("Home")
    assert (None, "wi-fi", "Password") in paths(profile_search.find(profile, "wifi password"))
    assert (None, "restrictions", "safariAllowPopups") in paths(profile_search.find(profile, "SAFARI pop"))
    # A word must be in the name of the field, or each field of the kind is a result.
    assert paths(profile_search.find(profile, "wi-fi")) != []
    assert (None, "wi-fi", "Password") not in paths(profile_search.find(profile, "wi-fi"))


def test_a_kind_is_found_by_its_name() -> None:
    assert (None, "web-clip", "") in paths(profile_search.find(Profile.create("Home"), "web clip"))


def test_the_selected_settings_come_first_and_then_the_others_of_the_profile() -> None:
    profile = Profile.create("Home")
    first, second = profile.add("wi-fi"), profile.add("wi-fi")
    profile.set(first, "SSID_STR", "Garden")
    found = profile_search.find(profile, "SSID_STR", second)
    assert paths(found)[:2] == [(second, "wi-fi", "SSID_STR"), (first, "wi-fi", "SSID_STR")]
    assert [result.used for result in found[:2]] == [False, True]
    assert "Garden" in found[1].place
    # The profile has this kind, so a result does not add it again.
    assert (None, "wi-fi", "SSID_STR") not in paths(found)


def test_a_password_is_not_in_a_result() -> None:
    profile = Profile.create("Home")
    profile.set(profile.add("wi-fi"), "Password", "long password")
    assert "long password" not in str(profile_search.find(profile, "password"))


def test_fields_in_the_entries_of_a_list_are_found() -> None:
    profile = Profile.create("Home")
    assert (None, "home-screen-layout", "Pages") in paths(profile_search.find(profile, "BundleID"))
    number = profile.add("home-screen-layout")
    profile.add_entry(number, "Pages")
    profile.add_entry(number, "Pages.0")
    assert (number, "home-screen-layout", "Pages.0.0.BundleID") in paths(profile_search.find(profile, "BundleID"))


def test_settings_of_an_unknown_payload_type_are_found_by_that_type() -> None:
    profile = Profile.create("Home")
    number = profile.add("com.example.other")
    assert paths(profile_search.find(profile, "example.other")) == [(number, "", "")]


def test_no_words_give_no_results() -> None:
    assert profile_search.find(Profile.create("Home"), "  ") == []
    assert profile_search.find(Profile.create("Home"), "no such setting") == []

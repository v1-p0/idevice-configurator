# ABOUTME: Unit tests for the local time of old dates, such as birthdays in a calendar.
# ABOUTME: Windows itself gives an error for each time before 1970.
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from system import read_time_zone

from idevice_configurator import exports, local_time


@pytest.fixture(autouse=True)
def two_hours_west(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "ABC+2")
    read_time_zone()
    yield
    monkeypatch.undo()
    read_time_zone()


@pytest.mark.parametrize("year", [1, 1950, 2026])
def test_each_year_has_a_local_time(year: int) -> None:
    moment = datetime(year, 6, 15, 1, tzinfo=UTC)
    local = local_time.convert(moment)
    assert local == moment
    assert local.utcoffset() == timedelta(hours=-2)
    assert (local.day, local.hour) == (14, 23)
    assert local_time.convert(local.replace(tzinfo=None), UTC) == moment


def test_an_event_before_1970_can_be_selected_by_its_day() -> None:
    record = {"start": "1950-06-15T01:00:00+00:00"}
    selection = exports.Selection(first=date(1950, 6, 14), last=date(1950, 6, 14))
    assert exports.select([record], selection) == [record]

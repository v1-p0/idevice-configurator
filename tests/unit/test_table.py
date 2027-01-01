# ABOUTME: Unit tests of the aligned columns that the command prints in a terminal.
# ABOUTME: They check wide characters, empty columns, long cells and the cut at the edge of the terminal.
from idevice_configurator import table


def test_columns_are_aligned() -> None:
    assert table.lines([["a", "first"], ["long", "second"]]) == ["a     first", "long  second"]


def test_wide_characters_take_two_columns() -> None:
    assert table.lines([["日本", "x"], ["abcd", "y"], ["e\u0301", "z"]]) == ["日本  x", "abcd  y", "e\u0301     z"]


def test_an_empty_column_is_left_out() -> None:
    assert table.lines([["a", "", "b"], ["c", "", "d"]]) == ["a  b", "c  d"]


def test_a_very_long_cell_moves_only_its_own_row() -> None:
    long = "k" * 60
    assert table.lines([[long, "x"], ["a", "y"]]) == [f"{long}  x", "a" + " " * 41 + "y"]


def test_nothing_is_cut_without_a_width() -> None:
    assert table.lines([["a", "b" * 500]]) == ["a  " + "b" * 500]


def test_a_line_is_cut_at_the_width() -> None:
    assert table.lines([["a", "a long description"]], width=10) == ["a  a long…"]
    assert table.lines([["a", "日本日本日本"]], width=8) == ["a  日本…"]


def test_the_first_cell_is_never_cut() -> None:
    assert table.lines([["k" * 30, "text"]], width=10) == ["k" * 30]


def test_a_long_middle_cell_leaves_space_for_the_next_ones() -> None:
    (line,) = table.lines([["a", "v" * 100, "required"]], width=80)
    assert line == "a  " + "v" * 23 + "…  required"


def test_no_rows_give_no_lines() -> None:
    assert table.lines([]) == []


def test_the_space_around_a_shortened_cell_is_left_out() -> None:
    assert table.lines([["a", " text "]], width=20) == ["a  text"]


def test_a_description_can_be_below_its_row() -> None:
    rows = [["a", "one", "a long description"], ["long", "two", ""]]
    assert table.lines(rows, width=14, below=True) == ["a     one", "    a long de…", "long  two"]

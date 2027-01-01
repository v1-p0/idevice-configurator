# ABOUTME: Aligns rows of text in columns, for a person who reads them in a terminal.
# ABOUTME: It can shorten the rows to the width of the terminal, but never the first cell, which names the row.
import unicodedata
from collections.abc import Sequence

GAP = "  "
INDENT = "    "
WIDEST_COLUMN = 40  # a longer cell moves the rest of its own row, not the column of all rows
WIDEST_SHORT_COLUMN = 24


def _width(text: str) -> int:
    """The number of terminal columns: East Asian characters and emoji take two, combining marks take none."""
    return sum(
        0 if unicodedata.combining(character) else 2 if unicodedata.east_asian_width(character) in "WF" else 1
        for character in text
    )


def _cut(text: str, width: int) -> str:
    if _width(text) <= width:
        return text
    if width < 1:
        return ""
    while _width(text) > width - 1:
        text = text[:-1]
    return f"{text.rstrip()}…"


def _pad(text: str, width: int) -> str:
    return text + " " * (width - _width(text))


def _join(cells: Sequence[str], widths: Sequence[int]) -> str:
    return GAP.join(_pad(cell, width) for cell, width in zip(cells, widths, strict=True)).rstrip()


def lines(rows: Sequence[Sequence[str]], *, width: int | None = None, below: bool = False) -> list[str]:
    """One line for each row, without the columns that are empty in all rows. With `width`, long rows are cut.

    With `below`, the last cell of a row is a description, and goes on a line of its own.
    """
    if below:
        names = lines([row[:-1] for row in rows], width=width)
        texts = [f"{INDENT}{row[-1].strip()}" if row[-1].strip() else "" for row in rows]
        pairs = zip(names, texts, strict=True)
        return [line if width is None else _cut(line, width) for pair in pairs for line in pair if line]
    if width is not None:
        rows = [[cell.strip() for cell in row] for row in rows]
    columns = [column for column in zip(*rows, strict=True) if any(column)]
    if width is not None:
        middle = [[_cut(cell, WIDEST_SHORT_COLUMN) for cell in column] for column in columns[1:-1]]
        columns[1:-1] = map(tuple, middle)
    widths = [min(max(map(_width, column)), WIDEST_COLUMN) for column in columns]
    aligned: list[str] = []
    for cells in zip(*columns, strict=True):
        name = _pad(cells[0], widths[0])
        rest = _join(cells[1:], widths[1:])
        if width is not None:
            rest = _cut(rest, width - _width(name) - len(GAP))
        aligned.append(f"{name}{GAP}{rest}".rstrip())
    return aligned

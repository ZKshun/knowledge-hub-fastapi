# Portions adapted to Python on 2026-12-01 from:
# pdf-parse 2.4.5 (Apache-2.0)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""pdf-parse 2.4.5 LineStore/Table geometry; see third-party notices."""

from dataclasses import dataclass, field

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.parsers.pdf_text import TextItem

TOLERANCE = 2


@dataclass(slots=True)
class Line:
    x1: float
    y1: float
    x2: float
    y2: float
    intersections: set[tuple[float, float]] = field(default_factory=set)

    @property
    def horizontal(self) -> bool:
        return abs(self.y1 - self.y2) < TOLERANCE

    @property
    def valid(self) -> bool:
        return (
            self.x2 - self.x1 > TOLERANCE
            if self.horizontal
            else (abs(self.x1 - self.x2) < TOLERANCE and self.y2 - self.y1 > TOLERANCE)
        )

    def intersection(self, other: "Line") -> bool:
        if not self.valid or not other.valid or self.horizontal == other.horizontal:
            return False
        horizontal, vertical = (self, other) if self.horizontal else (other, self)
        x, y = vertical.x1, horizontal.y1
        hit = (
            horizontal.x1 - TOLERANCE < x < horizontal.x2 + TOLERANCE
            and vertical.y1 - TOLERANCE < y < vertical.y2 + TOLERANCE
        )
        if hit:
            self.intersections.add((x, y))
            other.intersections.add((x, y))
        return hit


def _coordinates(line: Line) -> tuple[float, float, float]:
    return (line.y1, line.x1, line.x2) if line.horizontal else (line.x1, line.y1, line.y2)


def _line(horizontal: bool, fixed: float, start: float, end: float) -> Line:
    return Line(start, fixed, end, fixed) if horizontal else Line(fixed, start, fixed, end)


def _merge_nearby(group: list[Line]) -> list[Line]:
    group.sort(key=lambda line: _coordinates(line)[1])
    fixed, low, high = _coordinates(group[0])
    result = []
    for line in group[1:]:
        _, start, end = _coordinates(line)
        if start - high < TOLERANCE:
            low, high = min(low, start), max(high, end)
        else:
            if high > low:
                result.append(_line(line.horizontal, fixed, low, high))
            low, high = start, end
    # Preserve the original AND condition, including its coincident-end quirk.
    if not result or (_coordinates(result[-1])[1] != low and _coordinates(result[-1])[2] != high):
        result.append(_line(group[0].horizontal, fixed, low, high))
    return result


def _normalize(lines: list[Line]) -> list[Line]:
    result: list[Line] = []
    group: list[Line] = []
    for line in sorted(lines, key=lambda item: _coordinates(item)[0]):
        if group and abs(_coordinates(group[0])[0] - _coordinates(line)[0]) >= TOLERANCE:
            result.extend(_merge_nearby(group))
            group = []
        group.append(line)
    if group:
        result.extend(_merge_nearby(group))
    return result


@dataclass(slots=True)
class Cell:
    left: float
    top: float
    right: float
    bottom: float
    fragments: list[str] = field(default_factory=list)

    def contains(self, item: TextItem) -> bool:
        return self.left <= item.x <= self.right and self.top <= item.y <= self.bottom


@dataclass(slots=True)
class Table:
    horizontal: list[Line] = field(default_factory=list)
    vertical: list[Line] = field(default_factory=list)

    def add(self, line: Line) -> bool:
        candidates = self.vertical if line.horizontal else self.horizontal
        # Do not short-circuit: the original records every crossing as a side effect.
        intersections = [candidate.intersection(line) for candidate in candidates]
        if not any(intersections):
            return False
        (self.horizontal if line.horizontal else self.vertical).append(line)
        return True

    @staticmethod
    def _merge(lines: list[Line]) -> list[Line]:
        groups: dict[float, list[Line]] = {}
        for line in sorted(lines, key=lambda item: _coordinates(item)[0]):
            if len(line.intersections) > 1:
                groups.setdefault(_coordinates(line)[0], []).append(line)
        result = []
        for fixed, group in groups.items():
            group.sort(key=lambda item: _coordinates(item)[1])
            result.append(
                _line(
                    group[0].horizontal,
                    fixed,
                    _coordinates(group[0])[1],
                    _coordinates(group[-1])[2],
                )
            )
        return result

    def cells(self) -> list[list[Cell]]:
        self.horizontal = self._merge(self.horizontal)
        self.vertical = self._merge(self.vertical)
        rows = []
        for index in range(1, len(self.horizontal)):
            top, following = self.horizontal[index - 1], self.horizontal[index]
            middle = (top.y1 + following.y1) / 2
            verticals = [
                line
                for line in self.vertical
                if line.y1 <= middle <= line.y2 and top.intersection(line)
            ]
            rows.append(self._row(top, verticals, index))
        return rows

    def _row(self, top: Line, verticals: list[Line], index: int) -> list[Cell]:
        row = []
        for left, right in zip(verticals, verticals[1:], strict=False):
            middle = (left.x1 + right.x1) / 2
            bottom = next(
                (line for line in self.horizontal[index:] if line.x1 <= middle <= line.x2), None
            )
            if bottom is None:
                raise ValueError("No bottom table boundary")
            row.append(Cell(left.x1, top.y1, right.x1, bottom.y1))
        return row


def _fill(table: Table, horizontal: list[Line], vertical: list[Line]) -> None:
    vertical[:] = [line for line in vertical if not table.add(line)]
    horizontal[:] = [line for line in horizontal if not table.add(line)]


def table_cells(lines: list[Line]) -> list[list[list[Cell]]]:
    horizontal = _normalize([line for line in lines if line.valid and line.horizontal])
    vertical = _normalize([line for line in lines if line.valid and not line.horizontal])
    tables: list[Table] = []
    for remaining in (horizontal, vertical):
        while remaining:
            line = remaining.pop(0)
            existing = next((table for table in tables if table.add(line)), None)
            if existing is not None:
                _fill(existing, horizontal, vertical)
                continue
            table = Table([line], []) if line.horizontal else Table([], [line])
            _fill(table, horizontal, vertical)
            tables.append(table)
    return [table.cells() for table in tables if len(table.horizontal) + len(table.vertical) > 4]


def extract_tables(lines: list[Line], items: list[TextItem]) -> list[list[list[str]]]:
    tables = table_cells(lines)
    for item in items:
        matched = next(
            (cell for table in tables for row in table for cell in row if cell.contains(item)), None
        )
        if matched is not None:
            matched.fragments.append(item.text)
            if item.has_eol:
                matched.fragments.append("\n")
    return [
        [[javascript_trim("".join(cell.fragments)) for cell in row] for row in table]
        for table in tables
    ]

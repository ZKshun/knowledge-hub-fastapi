# Portions adapted to Python on 2026-12-01 from:
# ExcelJS 4.4.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

import math
import posixpath
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from typing import cast
from xml.etree import ElementTree

from openpyxl.cell.cell import Cell, MergedCell
from openpyxl.cell.rich_text import CellRichText
from openpyxl.reader.excel import ExcelReader
from openpyxl.utils.datetime import to_excel
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from knowledge_hub.modules.ingestion.markdown import clean_markdown, to_markdown_table
from knowledge_hub.modules.ingestion.parsers.zip_compat import JSZipArchive

# types-openpyxl leaves this SDK boundary untyped; these are its supported inputs.
_excel_serial = cast(Callable[[datetime | date | time | timedelta, datetime], float], to_excel)


def parse_xlsx(data: bytes) -> str:
    """Read OOXML cells, retaining ExcelJS value/row/merge semantics explicitly."""
    _read_all_files(data)
    workbook = _load_workbook(data, data_only=False)
    cached = _load_workbook(data, data_only=True)
    try:
        raw_cells = _raw_cells(data)
        parts = []
        for sheet, values in zip(workbook.worksheets, cached.worksheets, strict=True):
            parts.append(f"## {sheet.title}\n")
            numbers, inline_strings = raw_cells.get(sheet.title, ({}, set()))
            rows = _rows(sheet, values, workbook.epoch, numbers, inline_strings)
            parts.append(to_markdown_table(rows) if rows else "\n")
        return clean_markdown("\n".join(parts))
    finally:
        workbook.close()
        cached.close()


def _read_all_files(data: bytes) -> None:
    # ExcelJS inflates each non-directory entry before dispatching by its file name.
    # Mammoth/PPTX consumers of the shared archive retain their lazy reads.
    with JSZipArchive(data) as archive:
        for name in archive.namelist():
            if not name.endswith("/") and not archive.getinfo(name).external_attr & 0x10:
                archive.read(name)


def _load_workbook(data: bytes, *, data_only: bool) -> Workbook:
    reader = ExcelReader(BytesIO(data), data_only=data_only, rich_text=True)
    reader.archive.close()
    reader.archive = JSZipArchive(data)
    reader.valid_files = reader.archive.namelist()
    try:
        reader.read()
        return reader.wb
    finally:
        reader.archive.close()


def _raw_cells(data: bytes) -> dict[str, tuple[dict[str, float], set[str]]]:
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel_attribute = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with JSZipArchive(data) as archive:
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        relations = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {item.attrib["Id"]: item.attrib["Target"] for item in relations}
        result = {}
        for sheet in workbook.iter(namespace + "sheet"):
            target = targets[sheet.attrib[rel_attribute]]
            path = (
                target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            )
            xml = ElementTree.fromstring(archive.read(path))
            numbers = {}
            inline_strings = set()
            for cell in xml.iter(namespace + "c"):
                value = cell.find(namespace + "v")
                if cell.get("t", "n") == "n" and value is not None and value.text:
                    numbers[cell.attrib["r"]] = float(value.text)
                # ExcelJS keeps a rich-text object even when every run is empty.
                if (
                    cell.get("t") == "inlineStr"
                    and cell.find(namespace + "is/" + namespace + "r") is None
                ):
                    inline_strings.add(cell.attrib["r"])
            result[sheet.attrib["name"]] = numbers, inline_strings
        return result


def _rows(
    sheet: Worksheet,
    cached: Worksheet,
    epoch: datetime,
    numbers: dict[str, float],
    inline_strings: set[str],
) -> list[list[str]]:
    rows = []
    for cells in sheet.iter_rows():
        sources = [_master(sheet, cell) for cell in cells]
        populated = [
            index
            for index, cell in enumerate(sources)
            if cell.value is not None
            and not (cell.value == "" and cell.coordinate in inline_strings)
        ]
        if populated:
            rows.append(
                [
                    _cell_text(cell, cached[cell.coordinate], epoch, numbers.get(cell.coordinate))
                    for cell in sources[: populated[-1] + 1]
                ]
            )
    return rows


def _master(sheet: Worksheet, cell: Cell | MergedCell) -> Cell:
    if isinstance(cell, MergedCell):
        for area in sheet.merged_cells.ranges:
            if cell.coordinate in area:
                master = sheet.cell(area.min_row, area.min_col)
                assert isinstance(master, Cell)
                return master
        raise ValueError("Unresolved merged cell")
    return cell


def _cell_text(
    cell: Cell, cached: Cell | MergedCell, epoch: datetime, raw_number: float | None
) -> str:
    source = cached if cell.data_type == "f" else cell
    value = source.value
    # ExcelJS FormulaValue._copyModel discards falsy cached primitive results.
    if cell.data_type == "f" and not value:
        return ""
    if cell.hyperlink and not isinstance(value, str):
        return "[object Object]"
    if source.data_type == "e":
        return "[object Object]"
    if isinstance(value, (datetime, date, time, timedelta)):
        serial = raw_number if raw_number is not None else _excel_serial(value, epoch)
        offset = 1462 if epoch.year == 1904 else 0
        milliseconds = math.floor((serial - 25569 + offset) * 86400000 + 0.5)
        instant = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=milliseconds)
        return instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return _value_text(value)


def _value_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _number_text(float(value))
    if isinstance(value, CellRichText):
        return str(value)
    return "[object Object]"


def _number_text(value: float) -> str:
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    if 1e-6 <= abs(value) < 1e21:
        text = format(Decimal(repr(value)), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    coefficient, exponent = repr(value).split("e")
    return coefficient.removesuffix(".0") + "e" + f"{int(exponent):+d}"

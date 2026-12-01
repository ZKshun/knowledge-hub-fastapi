"""Rebuild synthetic XLSX inputs; never read user workbooks or a real .env."""

import argparse
import hashlib
import re
import struct
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent
BASELINE_SHA256 = "e4893e24b772571680bb755297f384b8dfb68b15d230a21d19b55c41f6eced59"
NAMESPACE = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ZIP_DATE = (2026, 12, 1, 10, 27, 38)
CORE_DATE = "2026-12-01T02:27:38Z"


def values_workbook() -> bytes:
    book = Workbook()
    book.properties.created = datetime(2026, 12, 1, 2, 27, 38)
    sheet = book.active
    assert sheet is not None
    sheet.title = "Dates and numbers"
    sheet.append(["serial", "display", "number"])
    serials = [0, 1, 59, 60, 61, 0.5, -1, 43832.12783564815]
    numbers = [1e-7, 1e-6, 1e20, 1e21, 9007199254740993, -0.0, 0.30000000000000004, 1e23]
    for serial, number in zip(serials, numbers, strict=True):
        sheet.append([serial, serial, number])
        sheet.cell(sheet.max_row, 2).number_format = "yyyy-mm-dd hh:mm:ss"
    stream = BytesIO()
    book.save(stream)
    book.close()
    output = BytesIO()
    with ZipFile(stream) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "docProps/core.xml":
                data = re.sub(
                    rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)",
                    lambda match: match[1] + CORE_DATE.encode() + match[2],
                    data,
                )
            entry.date_time = ZIP_DATE
            entry.create_system = 0
            entry.external_attr = (
                0x81B60000 if entry.filename.startswith("xl/worksheets/") else 0x1800000
            )
            target.writestr(entry, data)
    return output.getvalue()


def worksheet(baseline: bytes, cells: str, *, empty_shared: bool = False) -> bytes:
    output = BytesIO()
    xml = (
        f'<worksheet xmlns="{NAMESPACE}"><sheetData><row r="1">'
        f"{cells}</row></sheetData></worksheet>"
    ).encode()
    with ZipFile(BytesIO(baseline)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                data = xml
            elif empty_shared and entry.filename == "xl/sharedStrings.xml":
                data = f'<sst xmlns="{NAMESPACE}" count="1" uniqueCount="1"><si><t/></si></sst>'.encode()
            target.writestr(entry, data)
    return output.getvalue()


def unused_corrupt_entry(baseline: bytes, name: str, *, directory: bool = False) -> bytes:
    output = BytesIO()
    with ZipFile(BytesIO(baseline)) as source, ZipFile(output, "w") as target:
        for entry in source.infolist():
            target.writestr(entry, source.read(entry))
        extra = ZipInfo(name, ZIP_DATE)
        # Reproduce the archived Windows metadata, independent of the host OS.
        extra.create_system = 0
        extra.compress_type = ZIP_DEFLATED
        extra.external_attr = 0x10 if directory else 0x1800000
        target.writestr(extra, b"unreferenced bytes" * 10)
    data = bytearray(output.getvalue())
    with ZipFile(BytesIO(data)) as archive:
        entry = archive.getinfo(name)
        name_size, extra_size = struct.unpack_from("<HH", data, entry.header_offset + 26)
        start = entry.header_offset + 30 + name_size + extra_size
        data[start : start + entry.compress_size] = b"\xff" * entry.compress_size
    return bytes(data)


def generate(destination: Path) -> None:
    baseline = (ROOT.parent / "parser/fixtures/xlsx-basic.xlsx").read_bytes()
    if hashlib.sha256(baseline).hexdigest() != BASELINE_SHA256:
        raise ValueError("The pinned synthetic XLSX baseline has changed")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "values.xlsx").write_bytes(values_workbook())
    inputs = destination / "inputs"
    inputs.mkdir(exist_ok=True)
    variants = {
        "empty-inline": '<c r="A1" t="inlineStr"><is><t></t></is></c>',
        "trailing-empty-inline": (
            '<c r="A1" t="inlineStr"><is><t>head</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t></t></is></c>'
        ),
        "empty-str": '<c r="A1" t="str"><v></v></c>',
        "formula-zero": '<c r="A1"><f>1-1</f><v>0</v></c>',
        "empty-shared-string": '<c r="A1" t="s"><v>0</v></c>',
        "empty-rich-inline": '<c r="A1" t="inlineStr"><is><r><t></t></r></is></c>',
    }
    for name, cells in variants.items():
        (inputs / f"{name}.xlsx").write_bytes(
            worksheet(baseline, cells, empty_shared=name == "empty-shared-string")
        )
    for name, entry, directory in [
        ("unused-corrupt-deflate", "unused.bin", False),
        ("unused-corrupt-directory", "unused/", False),
        ("unused-corrupt-dos-directory", "unused.bin", True),
    ]:
        (inputs / f"{name}.xlsx").write_bytes(
            unused_corrupt_entry(baseline, entry, directory=directory)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output)

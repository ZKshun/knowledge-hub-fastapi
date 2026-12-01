# Portions adapted to Python on 2026-12-01 from:
# Mammoth.js 1.12.0 / python-mammoth 1.13.0 (BSD-2-Clause), xmldom 0.8.13 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""The fixed original Mammoth style map followed by Turndown/GFM conversion."""

import re
from io import BytesIO
from xml.dom import Node as DomNode
from xml.dom.minidom import parseString
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile

import mammoth

from knowledge_hub.modules.ingestion.markdown import clean_markdown
from knowledge_hub.modules.ingestion.parsers.html_markdown import html_to_markdown
from knowledge_hub.modules.ingestion.parsers.zip_compat import load_entries, read_entry

STYLE_MAP = "\n".join(
    [
        "p[style-name='Title'] => h1:fresh",
        "p[style-name='Subtitle'] => h2:fresh",
        *(f"p[style-name='Heading {level}'] => h{level}:fresh" for level in range(1, 5)),
        *(f"p[style-name='标题 {level}'] => h{level}:fresh" for level in range(1, 5)),
    ]
)
_NOT_ZIP = (
    "Can't find end of central directory : is this a zip file ? If it is, see "
    "https://stuk.github.io/jszip/documentation/howto/read_zip.html"
)
_NO_BODY = "Could not find the body element: are you sure this is a docx file?"
_XML_LOCATION = "\n@#[line:undefined,col:undefined]"
_WORD_NAMESPACES = {
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
}


class DocxParseError(ValueError):
    """A controlled original DOCX parser failure for the upload adapter."""


def parse_docx(data: bytes) -> str:
    """Parse synchronously; the dispatcher owns the worker-thread execution boundary."""
    try:
        archive = _Archive(data)
    except BadZipFile as exc:
        raise DocxParseError(_zip_error(data)) from exc
    try:
        html = _read_html(archive)
    except ExpatError as exc:
        raise DocxParseError(_xml_error(archive.last_xml, exc)) from exc
    except OSError as exc:
        # Both Mammoth implementations use this identical main-part failure.
        raise DocxParseError(str(exc)) from exc
    except ValueError as exc:
        if str(exc) == _NO_BODY:
            raise DocxParseError(_NO_BODY) from exc
        raise
    try:
        return clean_markdown(html_to_markdown(html))
    except ValueError as exc:
        raise DocxParseError(str(exc)) from exc


def _zip_error(data: bytes) -> str:
    if len(data) < 4:
        return f"End of data reached (data length = {len(data)}, asked index = 4). Corrupted zip ?"
    if data.startswith(b"PK\x03\x04"):
        return "Corrupted zip: can't find end of central directory"
    return _NOT_ZIP


class _Archive:
    """A per-call lazy reader; no shared patch, CRC check or unused-entry inflate."""

    def __init__(self, data: bytes) -> None:
        self.entries = load_entries(data)
        self.last_xml = ""

    def exists(self, name: str) -> bool:
        return name in self.entries and not name.endswith("/")

    def open(self, name: str) -> BytesIO:
        data = read_entry(self.entries[name])
        if name.endswith((".xml", ".rels")):
            self.last_xml = _normalize_xml(data.decode("utf-8", errors="replace"))
            xml = _bind_unknown_prefixes(self.last_xml)
            _check_xml_features(xml)
            data = xml.encode("utf-8")
        return BytesIO(data)

    def read_str(self, name: str) -> str:
        return read_entry(self.entries[name]).decode("utf-8", errors="replace")


def _read_html(archive: _Archive) -> str:
    # Thin instance injection derived from pinned Python Mammoth convert/docx.read
    # (Michael Williamson, BSD-2-Clause); all body/image conversion stays upstream.
    embedded = archive.read_str("mammoth/style-map") if archive.exists("mammoth/style-map") else ""
    options = mammoth.options.read_options(
        {
            "style_map": STYLE_MAP,
            "embedded_style_map": embedded,
            "output_format": "html",
            "convert_image": _recovering_image,
        }
    ).value
    paths = mammoth.docx._find_part_paths(archive)
    reader = mammoth.docx._part_with_body_reader(
        None, archive, part_paths=paths, external_file_access=False
    )
    notes = mammoth.docx._read_notes(reader, paths).value
    comments = mammoth.docx._read_comments(reader, paths).value
    document = mammoth.docx._read_document(
        archive, reader, notes=notes, comments=comments, part_paths=paths
    ).value
    return mammoth.conversion.convert_document_element_to_html(document, **options).value


def _recovering_image(image: object) -> list[object]:
    try:
        return mammoth.images.data_uri(image)
    except Exception:
        # Original recoveringConvertImage skips any failed image, retaining text.
        return []


def _normalize_xml(xml: str) -> str:
    # xmldom0.8.13 normalizes XML1.1 line separators before reading OOXML.
    xml = xml.lstrip("\ufeff")
    return re.sub("[\r\u0085\u2028]", "\n", re.sub("\r[\n\u0085]", "\n", xml))


def _bind_unknown_prefixes(xml: str) -> str:
    # xmldom accepts unbound names and treats them as unknown namespaces.
    # Expat requires bindings; these deliberately don't match Mammoth's OOXML URIs.
    root = re.search(r"<(?![!?/])([\w:.-]+)", xml)
    if root is None:
        return xml
    declared = set(re.findall(r"xmlns:([\w.-]+)\s*=", xml)) | {"xml", "xmlns"}
    used = set(re.findall(r"(?:</?|\s)([\w.-]+):[\w.-]+", xml))
    additions = "".join(
        f' xmlns:{prefix}="urn:unbound:{prefix}"' for prefix in sorted(used - declared)
    )
    return xml[: root.end(1)] + additions + xml[root.end(1) :]


def _xmldom(level: str, message: str) -> str:
    return f"{level}: [xmldom {level}]\t{message}" + _XML_LOCATION


def _check_xml_features(xml: str) -> None:
    # xmldom's XML entity map has only the five built-ins; a DTD doesn't extend it.
    searchable = re.sub(r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>", "", xml)
    searchable = re.sub(r"<!DOCTYPE[^\[>]*(?:\[[\s\S]*?\]\s*)?>", "", searchable)
    unknown = [
        entity
        for entity in re.findall(r"&\w+;", searchable)
        if entity not in {"&lt;", "&gt;", "&amp;", "&quot;", "&apos;"}
    ]
    if unknown:
        raise DocxParseError(_xmldom("error", "entity not found:" + unknown[-1]))
    if "<!" not in xml and not re.search(r"<(?:\w+:)?(?:t|instrText)\b[^>]*>[^<]*<", xml):
        return
    document = parseString(xml)
    for element in document.getElementsByTagName("*"):
        if element.namespaceURI not in _WORD_NAMESPACES or element.localName not in {
            "t",
            "instrText",
        }:
            continue
        children = [
            child
            for child in element.childNodes
            if child.nodeType in (DomNode.ELEMENT_NODE, DomNode.TEXT_NODE)
        ]
        if len(children) > 1 or (children and children[0].nodeType != DomNode.TEXT_NODE):
            # Mammoth JS Element.text accepts zero or exactly one text child.
            raise DocxParseError("Not implemented")


def _xml_error(xml: str, error: ExpatError) -> str:
    if not xml:
        return _xmldom("error", "invalid doc source")
    tags = list(re.finditer(r"<([\w:.-]+)\b([^<>]*?)>", xml))
    if not tags:
        return "Cannot read properties of null (reading 'tagName')"
    if error.code == 11:
        unknown = [
            entity
            for entity in re.findall(r"&\w+;", xml)
            if entity not in {"&lt;", "&gt;", "&amp;", "&quot;", "&apos;"}
        ]
        if unknown:
            return _xmldom("error", "entity not found:" + unknown[-1])
    if error.code == 8:
        return _duplicate_attribute_error(tags)
    # sax.fixSelfClosed compares the last closing-tag position. If even the root
    # self-closes, a following element triggers the DOM's second-root error.
    root = tags[0]
    if xml.rfind("</" + root[1]) < root.end() and len(tags) > 1:
        return _xmldom(
            "error",
            "element parse error: Error: Hierarchy request error: "
            "Only one element can be added and only after doctype",
        )
    return _xmldom("warning", "unclosed xml attribute")


def _duplicate_attribute_error(tags: list[re.Match[str]]) -> str:
    repeated = ""
    for tag in tags:
        seen: set[str] = set()
        for name in re.findall(r"([\w:.-]+)\s*=\s*['\"]", tag[2]):
            if name in seen:
                repeated = name
            seen.add(name)
    return _xmldom("fatalError", f"Attribute {repeated} redefined")

import re

from knowledge_hub.core.text import javascript_trim


def clean_markdown(text: str) -> str:
    return javascript_trim(re.sub(r"\n{4,}", "\n\n\n", text.replace("\r\n", "\n")))


def escape_table_cell(value: str) -> str:
    return javascript_trim(re.sub(r"\r?\n", " ", value.replace("|", "\\|")))


def to_markdown_table(rows: list[list[str]]) -> str:
    columns = max((len(row) for row in rows), default=0)
    if columns == 0:
        return ""
    lines = []
    for index, row in enumerate(rows):
        cells = [escape_table_cell(row[c] if c < len(row) else "") for c in range(columns)]
        lines.append(f"| {' | '.join(cells)} |")
        if index == 0:
            lines.append(f"| {' | '.join(['---'] * columns)} |")
    return "\n".join(lines) + "\n\n"


def get_extension(name: str) -> str:
    return name.rsplit(".", 1)[1].lower() if "." in name else ""


def title_from_filename(name: str) -> str:
    if not name:
        return "未命名文档"
    index = name.rfind(".")
    return name[:index] if index > 0 else name


def decode_upload_filename(name: str) -> str:
    # Multer first decodes header bytes as Latin-1. Node then keeps each UTF-16
    # unit's low byte before trying UTF-8; a replacement means keep the old name.
    data = name.encode("utf-16-le", errors="surrogatepass")[::2]
    decoded = data.decode("utf-8", errors="replace")
    return name if "\ufffd" in decoded else decoded

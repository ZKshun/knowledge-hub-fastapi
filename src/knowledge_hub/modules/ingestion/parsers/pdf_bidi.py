# Portions adapted to Python on 2026-12-01 from:
# PDF.js 5.4.296, Copyright 2024 Mozilla Foundation (Apache-2.0)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""PDF.js 5.4.296 bidi.js ordering, including its original neutral look-ahead.

Derived from Mozilla PDF.js, Apache-2.0; see THIRD_PARTY_NOTICES.md.
The source's fixed categories intentionally do not use Python's Unicode version.
"""

_BASE: tuple[str, ...] = tuple(
    (
        "BN BN BN BN BN BN BN BN BN S B S WS B BN BN BN BN BN BN BN BN BN BN BN "
        "BN BN BN B B B S WS ON ON ET ET ET ON ON ON ON ON ES CS ES CS CS EN EN "
        "EN EN EN EN EN EN EN EN CS ON ON ON ON ON ON L L L L L L L L L L "
        "L L L L L L L L L L L L L L L L ON ON ON ON ON ON L L L "
        "L L L L L L L L L L L L L L L L L L L L L L L ON ON "
        "ON ON BN BN BN BN BN BN B BN BN BN BN BN BN BN BN BN BN BN BN BN BN BN BN "
        "BN BN BN BN BN BN BN BN BN BN CS ON ET ET ET ET ON ON ON ON L ON ON BN ON "
        "ON ET ET EN EN ON L ON ON ON EN L ON ON ON ON ON L L L L L L L L "
        "L L L L L L L L L L L L L L L ON L L L L L L L L L "
        "L L L L L L L L L L L L L L L L L L L L L L ON L L "
        "L L L L L L"
    ).split(" ")
)
_ARABIC: tuple[str, ...] = tuple(
    (
        "AN AN AN AN AN AN ON ON AL ET ET AL CS AL ON ON NSM NSM NSM NSM NSM NSM NSM NSM NSM "
        "NSM NSM AL AL  AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL "
        "AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL "
        "NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM NSM AN AN AN AN "
        "AN AN AN AN AN AN ET AN AN AL AL AL NSM AL AL AL AL AL AL AL AL AL AL AL AL "
        "AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL "
        "AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL "
        "AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL AL "
        "AL AL AL AL AL AL AL AL AL AL AL AL AL AL NSM NSM NSM NSM NSM NSM NSM AN ON NSM NSM "
        "NSM NSM NSM NSM AL AL NSM NSM ON NSM NSM NSM NSM AL AL EN EN EN EN EN EN EN EN EN EN "
        "AL AL AL AL AL AL"
    ).split(" ")
)


def _category(code: int) -> str:
    if code <= 0xFF:
        return _BASE[code]
    if 0x590 <= code <= 0x5F4:
        return "R"
    if 0x600 <= code <= 0x6FF:
        return _ARABIC[code & 0xFF]
    if 0x700 <= code <= 0x8AC or 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:
        return "AL"
    return "L"


def bidi(value: str, *, vertical: bool) -> str:
    if not value or vertical:
        return value
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    chars = [encoded[index : index + 2] for index in range(0, len(encoded), 2)]
    kinds = [_category(int.from_bytes(char, "little")) for char in chars]
    count = sum(kind in ("R", "AL", "AN") for kind in kinds)
    if not count:
        return value
    size = len(chars)
    start = 0 if count / size < 0.3 and size > 4 else 1
    edge = "R" if start % 2 else "L"
    kinds = _marks_and_arabic(kinds, edge)
    _separators(kinds)
    kinds = _weak_numbers(kinds, edge)
    kinds = _neutral(kinds, edge)
    _reorder(chars, _levels(kinds, start))
    return b"".join(char for char in chars if char not in (b"<\0", b">\0")).decode(
        "utf-16-le", errors="surrogatepass"
    )


def _marks_and_arabic(kinds: list[str], edge: str) -> list[str]:
    last = edge
    for index, kind in enumerate(kinds):
        if kind == "NSM":
            kinds[index] = last
        else:
            last = kind
    last = edge
    for index, kind in enumerate(kinds):
        if kind == "EN":
            kinds[index] = "AN" if last == "AL" else "EN"
        elif kind in ("R", "L", "AL"):
            last = kind
    return ["R" if kind == "AL" else kind for kind in kinds]


def _separators(kinds: list[str]) -> None:
    size = len(kinds)
    for index in range(1, size - 1):
        if kinds[index] == "ES" and kinds[index - 1] == kinds[index + 1] == "EN":
            kinds[index] = "EN"
        if (
            kinds[index] == "CS"
            and kinds[index - 1] in ("EN", "AN")
            and kinds[index + 1] == kinds[index - 1]
        ):
            kinds[index] = kinds[index - 1]
    for index in range(size):
        if kinds[index] == "EN":
            for direction in (-1, 1):
                cursor = index + direction
                while 0 <= cursor < size and kinds[cursor] == "ET":
                    kinds[cursor] = "EN"
                    cursor += direction


def _weak_numbers(kinds: list[str], edge: str) -> list[str]:
    kinds = ["ON" if kind in ("WS", "ES", "ET", "CS") else kind for kind in kinds]
    last = edge
    for index, kind in enumerate(kinds):
        if kind == "EN":
            kinds[index] = "L" if last == "L" else "EN"
        elif kind in ("R", "L"):
            last = kind
    return kinds


def _neutral(kinds: list[str], edge: str) -> list[str]:
    size = len(kinds)
    index = 0
    while index < size:
        if kinds[index] == "ON":
            end = index + 1
            while end < size and kinds[end] == "ON":
                end += 1
            before = kinds[index - 1] if index else edge
            # PDF.js uses end + 1 here, not end; preserve that behavior.
            after = kinds[end + 1] if end + 1 < size else edge
            before = "L" if before == "L" else "R"
            after = "L" if after == "L" else "R"
            if before == after:
                kinds[index:end] = [before] * (end - index)
            index = end
        else:
            index += 1
    return [edge if kind == "ON" else kind for kind in kinds]


def _levels(kinds: list[str], start: int) -> list[int]:
    levels = []
    for kind in kinds:
        increment = (
            int(kind in ("L", "AN", "EN"))
            if start % 2
            else (1 if kind == "R" else 2 if kind in ("AN", "EN") else 0)
        )
        levels.append(start + increment)
    return levels


def _reorder(chars: list[bytes], levels: list[int]) -> None:
    lowest_odd = min((level for level in levels if level % 2), default=99)
    for level in range(max(levels), lowest_odd - 1, -1):
        first = -1
        for index, current in enumerate(levels):
            if current < level:
                if first >= 0:
                    chars[first:index] = reversed(chars[first:index])
                    first = -1
            elif first < 0:
                first = index
        if first >= 0:
            chars[first:] = reversed(chars[first:])

"""Fixed validator.js 13.15.35 default IsEmail and MinLength rules.

Derived from validator.js lib/isEmail.js, isFQDN.js, isByteLength.js and isLength.js.
Copyright (c) 2018 Chris O'Hara <cohara87@gmail.com>; MIT (see third-party notices).
Only the default options used by the original v7 decorators are exposed.
"""

import re

from knowledge_hub.core.text import JS_WHITESPACE

_FLAGS = re.IGNORECASE | re.ASCII
_SPACE = re.escape(JS_WHITESPACE)
_TLD = re.compile(
    r"(?:[a-z\u00a1-\u00a8\u00aa-\ud7ff\uf900-\ufdcf\ufdf0-\uffef]{2,}|xn[a-z0-9-]{2,})", _FLAGS
)
_DOMAIN_PART = re.compile(r"[a-z_\u00a1-\uffff0-9-]+", _FLAGS)
_USER_PART = re.compile(
    r"[a-z\d!#$%&'*+\-/=?^_`{|}~\u00a1-\ud7ff\uf900-\ufdcf\ufdf0-\uffef]+", _FLAGS
)
_QUOTED_USER = re.compile(
    rf"(?:[{_SPACE}\x01-\x08\x0b\x0c\x0e-\x1f\x7f\x21\x23-\x5b\x5d-\x7e\u00a0-\ud7ff\uf900-\ufdcf\ufdf0-\uffef]"
    r"|\\[\x01-\x09\x0b\x0c\x0d-\x7f\u00a0-\ud7ff\uf900-\ufdcf\ufdf0-\uffef])*",
    _FLAGS,
)


def _units(value: str) -> str:
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    return "".join(
        chr(int.from_bytes(encoded[index : index + 2], "little"))
        for index in range(0, len(encoded), 2)
    )


def minimum_length(value: object, minimum: int) -> bool:
    if not isinstance(value, str):
        return False
    units = _units(value)
    presentation = len(re.findall(r"[^\ufe0f\ufe0e][\ufe0f\ufe0e]", units))
    pairs = len(re.findall(r"[\ud800-\udbff][\udc00-\udfff]", units))
    return len(units) - presentation - pairs >= minimum


def _valid_domain(value: str) -> bool:
    parts = value.split(".")
    if len(parts) < 2 or _TLD.fullmatch(parts[-1]) is None:
        return False
    if any(character in JS_WHITESPACE for character in parts[-1]):
        return False
    for part in parts:
        if len(part) > 63 or _DOMAIN_PART.fullmatch(part) is None:
            return False
        if (
            re.search(r"[\uff01-\uff5e]", part)
            or part.startswith("-")
            or part.endswith("-")
            or "_" in part
        ):
            return False
    return True


def email_address(value: object) -> bool:
    if not isinstance(value, str):
        return False
    units = _units(value)
    if len(units) > 254:
        return False
    parts = value.split("@")
    domain = parts.pop()
    user = "@".join(parts)
    # encodeURI in the source rejects unpaired surrogates; do not silently replace them.
    if len(user.encode("utf-8")) > 64 or len(domain.encode("utf-8")) > 254:
        return False
    if not _valid_domain(_units(domain)):
        return False
    user_units = _units(user)
    if user_units.startswith('"') and user_units.endswith('"'):
        return _QUOTED_USER.fullmatch(user_units[1:-1]) is not None
    return all(_USER_PART.fullmatch(part) is not None for part in user_units.split("."))

# ECMAScript whitespace excludes Python NEL/control separators and includes BOM.
JS_WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)


def content_length(content: str) -> int:
    """Count UTF-16 code units, matching JavaScript string.length."""
    return len(content.encode("utf-16-le", errors="surrogatepass")) // 2


def javascript_trim(value: str) -> str:
    return value.strip(JS_WHITESPACE)


def node_utf8_string(value: str) -> str:
    # Node's pg/BSON UTF-8 encoders replace unpaired UTF-16 surrogates with U+FFFD.
    return value.encode("utf-16-le", errors="surrogatepass").decode("utf-16-le", errors="replace")


def utf16_prefix(value: str, length: int) -> str:
    """Keep the original JS slice result, including a possible unpaired surrogate."""
    if length < 0:
        raise ValueError("length must be nonnegative")
    return value.encode("utf-16-le", errors="surrogatepass")[: length * 2].decode(
        "utf-16-le", errors="surrogatepass"
    )

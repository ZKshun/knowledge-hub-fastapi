"""Fixed Node6.2 URL rules at the Python driver construction boundary."""

import re
from urllib.parse import quote, urlencode, urlsplit

from knowledge_hub.core.text import javascript_trim


class Error(ValueError):
    """The source driver raises plain Error for construction-time URI failures."""


def _query_context(raw: str, uri: str) -> dict[str, str]:
    context: dict[str, str] = {}
    for pair in javascript_trim(raw).split("&"):
        parts = pair.split("=")
        if len(parts) != 2:
            raise Error(f"Invalid parameters: '{','.join(parts)}' in URL '{uri}'.")
        key, value = map(javascript_trim, parts)
        if not key:
            raise Error(f"Illegal empty key in URL query '{uri}'")
        if not value:
            raise Error(f"Illegal empty value in URL query '{uri}'")
        if key in context:
            raise Error(f"Duplicated query parameters with key '{key}' in URL '{uri}'")
        context[key] = value
    return context


def _address(authority: str) -> str:
    authority = authority.rsplit("@", 1)[-1]
    if authority.startswith("["):
        end = authority.find("]")
        host, port = authority[: end + 1], authority[end + 1 :].removeprefix(":")
    else:
        host, _, port = authority.partition(":")
    host = javascript_trim(host)
    if not host:
        raise Error(f"Illegal host {host}")
    numeric = re.match(r"^[+-]?\d+", javascript_trim(port))
    return f"{host}:{int(numeric.group()) if numeric else 7687}"


def driver_uri(uri: str) -> str:
    value = javascript_trim(uri)
    scheme = value.split("://", 1)[0] if "://" in value else None
    parsed = urlsplit(value if scheme is not None else "none://" + value)
    address = _address(parsed.netloc)
    # The source validates the host/query before checking its case-sensitive scheme.
    context = _query_context(parsed.query, uri) if "?" in value else {}
    if scheme not in {"bolt", "bolt+s", "bolt+ssc", "neo4j", "neo4j+s", "neo4j+ssc"}:
        raise Error(f"Unknown scheme: {scheme if scheme is not None else 'null'}")
    if scheme.startswith("bolt") and context:
        raise Error(f"Parameters are not supported with none routed scheme. Given URL: '{uri}'")
    # Python decodes routing query values; encode the source's undecoded values once.
    query = "?" + urlencode(context, quote_via=quote) if context else ""
    return f"{scheme}://{address}{query}"

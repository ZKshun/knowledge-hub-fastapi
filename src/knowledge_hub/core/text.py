def content_length(content: str) -> int:
    """Count UTF-16 code units, matching JavaScript string.length."""
    return len(content.encode("utf-16-le", errors="surrogatepass")) // 2

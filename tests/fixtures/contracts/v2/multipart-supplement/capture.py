import asyncio
import base64
import hashlib
import json
from pathlib import Path

import httpx

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore

DISP = b'Content-Disposition: form-data; name="file"; filename="a.txt"'
CASES = []


def add(name, header=DISP, *, boundary=b"probe-v2", data=b"abc", before=b"", suffix=b""):
    body = (
        before
        + b"--"
        + boundary
        + b"\r\n"
        + header
        + b"\r\n\r\n"
        + data
        + b"\r\n--"
        + boundary
        + b"--\r\n"
        + suffix
    )
    CASES.append((name, body, "multipart/form-data; boundary=" + boundary.decode()))


add("plain")
add("preamble", before=b"Ignored MIME preamble\r\n")
add("long-boundary", boundary=b"z" * 230)
add("folded-disposition", b'Content-Disposition: form-data;\r\n name="file";\r\n\tfilename="a.txt"')
add("tab-after-colon", b'Content-Disposition:\tform-data; name="file"; filename="a.txt"')
for size in [16380, 16381, 16382, 16383, 16384, 16385]:
    # len(header + terminating blank line) = size
    filler = size - len(DISP) - len(b"\r\nX: ") - 4
    add(f"headers-{size}", DISP + b"\r\nX: " + b"x" * filler)
for n in [1998, 1999, 2000, 2001]:
    add(f"header-count-before-{n}", b"X:\r\n" * n + DISP)
add("empty-filename", b'Content-Disposition: form-data; name="file"; filename=""')
add("empty-name", b'Content-Disposition: form-data; name=""; filename="a.txt"')
add("no-name-file", b'Content-Disposition: form-data; filename="a.txt"')
add(
    "no-name-empty-octet",
    b"Content-Disposition: form-data\r\nContent-Type: application/octet-stream",
)
add(
    "filename-star",
    b"Content-Disposition: form-data; name=\"file\"; filename*=UTF-8''%E4%B8%AD%E6%96%87.txt",
)
add(
    "filename-star-with-filename",
    b'Content-Disposition: form-data; name="file"; filename="a.txt"; filename*=UTF-8\'\'%E4%B8%AD%E6%96%87.txt',
)
add(
    "duplicate-name", b'Content-Disposition: form-data; name="file"; name="other"; filename="a.txt"'
)
add("invalid-content-type", DISP + b"\r\nContent-Type: INVALID")
add("upper-content-type", DISP + b"\r\nContent-Type: TEXT/PLAIN")
add("disposition-leading-space", b'Content-Disposition:  form-data; name="file"; filename="a.txt"')
add("empty-header", b"")
add("header-lf", DISP + b"\nX: x")
add("filename-dot", b'Content-Disposition: form-data; name="file"; filename="."')
add("filename-dotdot", b'Content-Disposition: form-data; name="file"; filename=".."')
add("filename-trailing-slash", b'Content-Disposition: form-data; name="file"; filename="a.txt/"')


async def main():
    app = create_app(Settings(_env_file=None, rustfs_enabled=False), document_store=MemoryStore())
    results = []
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(base_url="http://127.0.0.1:3102", trust_env=False, timeout=5) as old,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as new,
    ):
        for name, body, content_type in CASES:
            row = {
                "name": name,
                "request": {
                    "body_base64": base64.b64encode(body).decode(),
                    "sha256": hashlib.sha256(body).hexdigest(),
                    "content_type": content_type,
                },
            }
            for label, client in [("original", old), ("python", new)]:
                try:
                    response = await client.post(
                        "/documents/upload/parse",
                        content=body,
                        headers={"content-type": content_type},
                    )
                    value = response.json()
                    value.pop("documentId", None)
                    row[label] = {"status": response.status_code, "body": value}
                except Exception as error:
                    row[label] = {"exception": type(error).__name__}
            results.append(row)
            print(
                name,
                "MATCH"
                if row["original"] == row["python"]
                else json.dumps({"old": row["original"], "new": row["python"]}, ensure_ascii=True),
                flush=True,
            )
    return results


if __name__ == "__main__":
    observations = asyncio.run(main())
    Path(".local/multipart-v2-probes.json").write_text(
        json.dumps(
            {"source_sha": "4e4610079bf9fe43d7ee3bf9e2765996556a91e1", "cases": observations},
            ensure_ascii=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

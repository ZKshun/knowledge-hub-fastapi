# Multipart supplementary source observations

`original.json` contains 30 synthetic requests sent to the unchanged NestJS v2
service at loopback port 3102, fixed source SHA
`4e4610079bf9fe43d7ee3bf9e2765996556a91e1`. Only generated documentId is removed
from these response-only observations; the existing 52-case corpus separately
checks both databases. Every request retains its full body and SHA-256.

`capture.py` is the original capture/probe program. With the dedicated original
service running and this Python project installed, run it from repository root
with `PYTHONPATH=.`. It generates requests from literals, writes a new comparison
to `.local/multipart-v2-probes.json`, and never edits this accepted evidence.
It creates synthetic documents in the dedicated legacy test database.

The replay additionally splits each identical body into 1-byte and 19-byte chunks
to check transport chunk independence. Initial Python replay differences were
recorded before the compatibility fix; originals are never normalized to them.

`charsets.json`, `parameters.json`, and `fields.json` are separate direct-tool
observations, rather than HTTP responses. Their 24/3/3 cases respectively call
Busboy's decoder, Busboy's header parameter parsers, and append-field followed by
the original UploadParseDto through Nest's ValidationPipe (whitelist, transform,
and forbidNonWhitelisted enabled). They retain the original undefined decoder
results and validation messages. All inputs are synthetic.

To reproduce these three files, use Node **v22.23.2** and an isolated export of
source commit `4e4610079bf9fe43d7ee3bf9e2765996556a91e1`. See the source export
procedure in `docs/versions/v2/contract-baseline.md`; install its locked dependencies with
`pnpm install --frozen-lockfile` and build it with `pnpm run build`. Do not start
the service. The export needs its original `package.json`, `pnpm-lock.yaml`,
source DTO, compiled DTO, and installed dependency tree. It needs no `.env`,
database, HTTP listener, or existing application data.

From this Python repository root, with `.local/legacy-v2` as that export:

```powershell
node tests/fixtures/contracts/v2/multipart-supplement/capture-tools.cjs .local/legacy-v2 .local/multipart-tools-recapture-001
```

The output's parent directory must exist; the output directory itself must not
exist and must be outside the source export and this evidence directory. Every
write uses exclusive creation. `manifest.json` pins source/dependency bytes and
accepted evidence/tool bytes; guards run before loading the original tools.
The script reads only input recipe fields from the accepted JSON and computes
every result by calling the original code. It imports neither AppModule nor the
HTTP/database bootstrap. No accepted JSON is rewritten.

Compare the new observations byte for byte, including UTF-8 encoding and final
LF, with the accepted files. For example:

```powershell
@'
from pathlib import Path
accepted = Path("tests/fixtures/contracts/v2/multipart-supplement")
captured = Path(".local/multipart-tools-recapture-001")
for name in ("charsets.json", "parameters.json", "fields.json"):
    assert (accepted / name).read_bytes() == (captured / name).read_bytes(), name
    print(name, "byte-identical")
'@ | .venv/Scripts/python.exe -
```

These guards document the exact original tools used by the probes. The manifest
was added later for reproducibility; it does not claim a full dependency-tree
hash was recorded at the time of the original observations.

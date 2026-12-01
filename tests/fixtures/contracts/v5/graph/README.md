# Fixed v5 Graph evidence

Source: `bb867d5e75d1c62d0d25243dd2f636492663b0fa`; Node22.23.2,
pnpm12.5.1, neo4j-driver/core/bolt-connection6.2.0. Only synthetic content,
credentials and loopback services are used. No `.env` is loaded.

| Record | Actual observation | Boundary |
| --- | --- | --- |
| `calls.json` | 51 invocations of compiled original GraphBuildService, complete Cypher bytes/parameters, session/close/log/return/errors | Driver/chunker/extractor collaborators are controlled; not a real database |
| `driver-bolt.json` | Six actual Node6.2 driver scenarios on a synthetic Bolt5.7 TCP peer | RUN idempotent one retry; PULL/ordinary/EOF error; summary before await completes; not a Neo4j fault injection |
| `drop-batch.json` | Original Graph batch log when a real Node6.2 driver receives TCP EOF after Q1 RUN | Synthetic Bolt5.7 peer; one RUN, caught failure, source message retained; supplements rather than replaces the six prior records |
| `real.json` | Ten original graph operations, snapshots, seven parameter types and independent-session commit visibility | Real dedicated Neo4j; fixed application clock, database relation datetime retained as actual raw values |
| `config.json` | Five driver constructions/defaults plus real wrong-password initialization/degradation | No graph writes in authentication probe |
| `uri.json`, `uri-query.json` | 18 actual Node URI constructions and parsed target/context/errors | No network required; only the locked parser/driver |

The `*-manifest.json` files bind output bytes, all exported/compiled source files,
recipe scripts and the root source-build manifest. Selected driver internals also
have SDK byte hashes. The root build copy is `../lifecycle/source-build.json`.
Source exports can be CRLF; manifests retain fixed Git LF hashes separately.
Frozen evidence is never overwritten by a new run (`flag: wx`).

The first call capture intercepted the package's top-level `driver`, while the
compiled application uses its `default.driver`. It therefore observed real
unavailable localhost initialization instead of the intended collaborator trace.
Its complete original bytes and exact harness are retained under
`diagnostics/unintercepted/`; these are failed-attempt history, not parity goldens.
The corrected harness patches the default export and refuses success unless the
normal scenario actually reaches Q7. `calls.json` is that corrected capture.

## Reproduction

Prepare the fixed source export/build using the repository's v5 procedure and
its `.local/v5-source-build-manifest.json`, then use a new output directory:

```powershell
node scripts/legacy_v5/graph_capture.cjs .local/legacy-v5 .local/graph-recapture
node scripts/legacy_v5/graph_driver_capture.cjs .local/legacy-v5 .local/graph-recapture
node scripts/legacy_v5/graph_drop_capture.cjs .local/legacy-v5 .local/graph-recapture
node scripts/legacy_v5/graph_config_capture.cjs .local/legacy-v5 .local/graph-recapture
node scripts/legacy_v5/graph_uri_capture.cjs .local/legacy-v5 .local/graph-recapture
node scripts/legacy_v5/graph_uri_query_capture.cjs .local/legacy-v5 .local/graph-recapture
node scripts/legacy_v5/graph_real_capture.cjs .local/legacy-v5 .local/graph-recapture
```

The real capture deliberately requires an empty dedicated original instance at
`bolt://127.0.0.1:57687`, user `neo4j`, synthetic password
`local-graph-contract-only`. It refuses another URI/nonempty database. Do not
point it at shared/user graphs: the source Q2 globally deletes orphan entities.
The original instance and Python57688 use independent new volumes from
`neo4j@sha256:d8f4c156caa3af76499134947deb11d13042e471d9733060449f2a01eb7a248e`;
actual Neo4j/APOC are2026.08.1 (server components also preserved in real manifest).

Regular replay needs no original Node checkout: unit tests use the checked-in
records; real tests use Python neo4j6.2.0 and an isolated target. Enable with
`KH_RUN_GRAPH_NEO4J_TESTS=1`; `KH_TEST_NEO4J_URI` defaults to
`bolt://127.0.0.1:57688`. Tests clean only their own `v5-graph-real-` records.
They compare relation datetime by presence/type because it is independently
generated server time; the original raw timestamp remains untouched in the file.

These records do not claim exhaustive TLS/routing clusters, every malformed URI,
all concurrent graph interleavings or every server/network error string. They
prove the listed source paths and the matching implementation boundaries.

The independent-review EOF regression now compares the exact driver message and
the Graph batch log. The sole count exception is PULL for `drop_run`: the peer can
close before reading an already-pipelined PULL. This does not exempt the error
message or RUN count. The adapter only translates Python6.2's read-defunct
`ServiceUnavailable` caused by `OSError("No data")`; other error shapes retain
their original exception and message.

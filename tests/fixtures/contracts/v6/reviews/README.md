# Fixed v6 review persistence evidence

Original commit: `95917a30f695cb8df97e1f7f0060aeba033b50ab`. Node `22.23.2`, pnpm `12.5.1`, TypeORM `0.3.27`; original frozen lock and original compiled `DocumentReviewService` are used without edits. `manifest.json` binds all 52 exported source/config/DDL files, 133 compiled artifacts, both collector recipes, five dependency files, and the exact `direct.json` bytes. Git blob LF hashes and actual export CRLF hashes are distinct in the build record.

`direct.json` contains **81 sequential cases and 3 controlled concurrency cases** against real PostgreSQL and Mongoose/Mongo in the explicitly isolated `knowledge_hub_legacy_v6_review` database. It records each recipe, before/after rows, raw SQL and parameters, return/error, Mongo read, publisher arguments, and service logs. Date/BSON values use BSON EJSON tags; generated review IDs and original timestamps remain unchanged. PostgreSQL raw timestamp text is also recorded.

The collector invokes the original service directly. The publisher is a recorded boundary, and declared faults/barriers are injected there or at the Mongo read/real PostgreSQL trigger boundary. These are **not HTTP or real RabbitMQ captures**. HTTP evidence and complete three-pipeline delivery are separate version tasks. No model API is called.

The original queries establish items-before-conditional-COUNT; missing first page and nonfull tail omit COUNT, full page and out-of-range empty page run COUNT. Concurrent submissions both create pending records; concurrent approvals/approval-rejection can both succeed. The final winner of an unconstrained concurrent save is an observation, not a new deterministic winner rule.

`reject-document-save-failure` starts from status3 and reaches a real rejecting PostgreSQL UPDATE trigger after committing the review. `reject-noop-document-save-trigger` starts from status0, successfully commits the review, reloads the unchanged document, and never executes UPDATE. The latter is a no-op control, not an untriggered fault counted as passing fault coverage.

`original.sql` is the fixed export's exact DDL bytes, matched to the build manifest source entry. Python store tests use the now-ready official migration in a fresh schema; root separately compares that schema with the fixed DDL. No extra unique-pending/FK/check constraint is added.

`save-boundaries.json` adds **4 real TypeORM save cases**: unchanged entity does not UPDATE; an old full snapshot overwrites a concurrent changed field; deletion after the initial read causes save to INSERT again; saving the partial new entity with an already-existing ID changes only its supplied fields. Its separate manifest binds `review_save_capture.cjs`, the same fixed build manifest, Node version, and output bytes. The direct-service 81+3 record and its recipes remain byte-for-byte unchanged. This supplement is the actual `.local/v6-review-save-002` capture (001 preceded the explicit Node-version provenance field).

Reproduce only against the project's local synthetic services; the first capture checks that the named database does not exist before creating it and adds a dedicated ownership comment. Subsequent capture refuses a database without that comment. The Node collector checks this comment again before resetting only its own two tables and own Mongo collection.

```powershell
.venv/Scripts/python.exe scripts/legacy_v6/review_capture.py --source-export .local/legacy-v6 --build-manifest .local/v6-source-build-manifest.json --output .local/review-fresh-capture --initialize-database --node D:/lxs-software/nodejs/node.exe
```

Omit `--initialize-database` for an already-owned evidence database. Use a new output directory; existing raw output is never overwritten. The initial archived run was `.local/v6-review-capture-003`; the current candidate is the real recapture `.local/v6-review-capture-004` described below. Initial bootstrap 001 failed while reading TypeORM package metadata before any review operation; 002 was retained as a preliminary source capture, then 003 added explicit no-op/fault and out-of-range pagination controls. 003 was the first complete fixture. Production Python expected values were not used to generate it or its replacement.

`bigint.json` adds **80 original read observations and 7 zero-row UPDATE observations**. Each of the four original ID read paths first runs seven valid empty queries; the inputs then cover PostgreSQL whitespace, sign/radix/underscore syntax, int64 bounds, invalid syntax/range, NUL, and lone UTF16. The UPDATE probe uses a second real connection to commit deletion after the original TypeORM reload and immediately before its unmodified UPDATE. Even with zero matching rows, invalid BIGINT parameters fail with the original PostgreSQL SQLSTATE/message; the independently committed deletion remains. COUNT is a separate control. This is real PostgreSQL with original compiled code, not a fabricated error or a Python-derived expected value.

The dedicated manifest binds the unchanged build manifest, Node version, `review_bigint_capture.cjs`, and raw output bytes. The original 81+3 and four-save supplements remain unchanged. Capture 001 failed JavaScript syntax checking before database access; 002 exposed a collector trace-array alias that appended the next operation's warmup to the preceding record. Both raw attempts are retained in `.local`. Final 003 snapshots each query trace and asserts exactly one original SQL statement for every read; it is the archived fixture. No output was hand-edited.

```powershell
$env:TZ='UTC'
D:/lxs-software/nodejs/node.exe scripts/legacy_v6/review_bigint_capture.cjs .local/legacy-v6 .local/v6-source-build-manifest.json .local/review-bigint-fresh
```

This supplement requires the already-owned evidence database and resets only its review table after checking the exact database name and ownership comment. It does not touch the main HTTP database or source files. Python regression prewarming of the same UPDATE shape additionally exercises asyncpg generic plans; it is a driver adaptation check, not a claim that TypeORM uses named prepared statements.

On 2026-12-02 the full strict-mypy gate found that the Python wrapper returned the `Any` from `json.loads` despite its declared `dict[str, object]` result. The only recipe change adds `typing.cast` at that return (no new validation or altered values). Before this change, both old recipes, the complete capture-003 directory, and the old public candidate were copied byte-for-byte with a hash audit to `.local/v6-review-pre-typecheck/`. After the full 186-file mypy gate passed, the changed wrapper actually reran the fixed original service to new output `.local/v6-review-capture-004` (81 sequential + 3 concurrent, identical recipes). Its new raw `direct.json` and generated `manifest.json` are the current candidate; old hashes were not merely rewritten. The four-save and BIGINT supplements, their collectors, and original DDL remain unchanged.

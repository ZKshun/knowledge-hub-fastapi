# Fixed original v3 publish and reader observations

Source: `96707be645ed649dbf306b2c8585016dbb4f7ebc`, Node `22.23.2`, pnpm `12.5.1`.
The source is exported from the read-only original repository; dependencies were
installed from its frozen lock and Nest compiled by the root task. The independent
build manifest binds 44 source files and 109 compiled artifacts.

`cases.json` contains 31 synthetic **inputs**, not expected results. `original/`
contains 32 real HTTP requests (one repeated publish), exact response entity bytes,
response headers, before/after PostgreSQL rows and MongoDB Extended JSON records,
and 33 calls to the actual compiled original `loadDocumentsByIds` reader.
`original/manifest.json` hashes every raw artifact. It is copied unchanged from
the capture directory; no response, ID, timestamp, body shape or DB state is normalized.

`original-utc/` is a second, complete fresh-ID capture with the same 31 recipes,
32 HTTP observations and 33 reader calls. The first reader subprocess inherited
Windows UTC+8, unlike the original HTTP launcher (`TZ=UTC`), so its PostgreSQL
`timestamp without time zone` values were interpreted eight hours earlier. Its
raw output is retained unchanged as environment-specific evidence. The second
capture explicitly sets reader `TZ=UTC`, records that setting in its manifest,
and supplies the date-sensitive reader regression oracle. HTTP uses `original/`.
The initial recorder bytes remain in `recipes/publish_capture.initial.py.bin`,
bound by the initial manifest; the UTC manifest binds the current recorder.

The recorder verifies exported TypeScript/config/lock files against fixed Git blobs.
The export uses CRLF; only CRLF-to-LF equivalence is accepted, with both actual and
Git-blob SHA-256 plus the explicit derivation saved in `original/source.json`.
All compiled files must match `source-build.json`, including rejecting extra or
missing files. The original export must not contain `.env`.

The root task started original HTTP `127.0.0.1:3104` with dedicated database
`knowledge_hub_legacy_v3` on PostgreSQL 55432 / MongoDB 57017, RabbitMQ vhost
`legacy-v3`, ES 59200, local synthetic Embedding 58103, dimension 4, and RustFS off.
Its reported launcher/node PIDs were 65168/69392. The recorder checked HTTP readiness
and actual SQL database name. PID attribution comes from the root launcher; this
recorder did not start or stop any service and cannot independently inspect Windows
processes under its current permissions.

Capture command (run only after the root task prepares those dedicated services):

```powershell
.venv/Scripts/python.exe -m scripts.legacy_v3.publish_capture `
  --source-export .local/legacy-v3 `
  --reference-repository ../knowledge-hub-backend `
  --build-manifest .local/v3-source-build-manifest.json `
  --output .local/v3-publish-capture-NEW `
  --mode mq-enabled-real-broker-local-embedding
```

It refuses other HTTP/database targets and requires a new `.local` output directory.
Each case receives fresh synthetic IDs and is retained; the recorder deletes no
document. The PG failure case temporarily installs a uniquely named trigger that
rejects updates **only to its one synthetic row**, then removes only that trigger
and function. Invalid Mongo ObjectId exercises the original post-commit query error
without interrupting a shared Mongo service. No real environment file or credential
is read. Original reader probing constructs its actual class with real TypeORM and
Mongoose connections; unused write dependencies are not initialized, and no second
Nest application/consumer is started.

For repeatable captures the current recorder appends each fresh document ID to
the recipe's intentionally invalid `content_id` prefix. The exact resulting
value is recorded in the raw PG row. The first UTC attempt, retained only in
`.local/v3-publish-capture-utc-002`, stopped before reader/HTTP capture because
the original literal `not-an-object-id` already occupied its unique PG column.
That incomplete attempt is not an accepted observation. The successful UTC
capture used `.local/v3-publish-capture-utc-003`; its files are copied unchanged.

Observed boundaries include raw SQL status 9/-1 returning 400; invalid contentId
returning 500 after PG status becomes 1; failed PG UPDATE keeping status 0; null or
missing content becoming `""`; and number/bool/object/array content passing through
unchanged. A minimal Mongo record succeeds without contentLength/version/timestamps.
The reader includes archived/raw-status rows, preserves duplicates, omits deleted
or missing PG rows, and propagates loading errors. These are source observations,
not repaired behavior. This archive records HTTP/PG/Mongo and direct reader outcomes;
MQ/ES success requires the separate real broker/vector evidence.

Python replay uses an isolated migrated schema and Mongo collection per test.
It compares full HTTP JSON (including number versus bool), every PG column and
every Mongo field. Only the two new publish timestamps are matched against the
actual execution window and their exact PG-to-response millisecond relation.
Reader replay compares all returned fields and dates, preserves duplicate input
order, and checks that both stores remain unchanged. Internal Node error class
names are retained in raw evidence; Python verifies the corresponding native
SQL/ObjectId errors, whose HTTP envelope is separately compared as 500.

`interleavings/` adds two actual original service observations. The recorder
wraps only the completion of the primary EntityManager's first real `findOne`:
before returning its already-loaded entity it awaits a complete original
`DocumentService.update(title)` or `remove` on a second real DataSource. No
find/save/Mongo result is fabricated. The publisher is a recording callback,
so these observations make no broker-delivery claim. Full raw stdout/stderr,
SQL trace, intermediate row/body, final result and PG/Mongo snapshots are saved.
The second probe includes the intermediate snapshots; the earlier diagnostic
`.local/v3-publish-races-001` remains local and is not used by regression tests.

This confirms TypeORM's save contract beyond the initial HTTP cases: fixed
`SubjectDatabaseEntityLoader.js:85-110` reloads the row before the save transaction;
`SubjectChangedColumnsComputer.js:29-151` compares every defined entity column,
including `updatedAt`, against that row; `EntityPersistExecutor.js:125-151`
starts and commits the write transaction afterwards. Thus the saved publication
can overwrite the intervening title/deleted/updatedAt values with its original
snapshot. After concurrent remove the original PG row becomes undeleted while
Mongo stays deleted and returned content is empty. The port must preserve this
observed race rather than add a lock, pending journal gate or compensation.

Reproduce with `python -m scripts.legacy_v3.publish_race_capture` and the same
source-export/reference-repository/build-manifest arguments above, selecting a
new `.local` output directory. The interleaving manifest binds both scripts,
the shared seed/source guard, fixed source/build metadata and every raw file.

`reader-json-ids/` records 10 further calls to the unchanged original loader with
raw JSON values inside `documentIds`: safe numeric ID, whole/fractional number,
null, both booleans, object, object with id, empty array and numeric array.
The dedicated safe integer row is synthetic and below 2^53. Numeric and whole
number IDs load it; `null` ignores the id predicate and returns an unspecified
first non-deleted row (including Archived). The regression seeds precisely the
observed null-selected row and does not claim a stable global row order.
Other shapes cause PG syntax errors after `pg@8.22.0/lib/utils.js:14-89`
`prepareValue` converts scalars, arrays and objects to wire parameters; TypeORM
0.3.27 `SelectQueryBuilder.js:2524-2539` skips null by default. This is narrower
than accepting every object through Python `str()`. Complete error strings and
returned JSON types are preserved. Source mode remains `TZ=UTC`; selected rows
and Mongo bodies are saved after the read, and the safe seed has explicit equal
before/after snapshots. Run `python -m scripts.legacy_v3.publish_reader_ids_capture`
with the same four capture arguments to reproduce.

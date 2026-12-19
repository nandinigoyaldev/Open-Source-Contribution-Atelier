# Resumable Data Exports

A pipeline for exporting large datasets: bounded memory, checkpointed progress, resume after a worker restart, cancellation, and cleanup of abandoned jobs. Code: `backend/apps/data_exports/`. (The GDPR export in `docs/EXPORT.md` is a separate, single-request export of everything about a user.)

## Using it

| Request | Does |
|---|---|
| `GET /api/exports/` | the datasets and formats on offer, and your last 50 exports |
| `POST /api/exports/` `{"dataset": "notifications", "format": "csv"}` | starts an export, answers `202` with the job |
| `GET /api/exports/<id>/` | status and progress |
| `POST /api/exports/<id>/cancel/` | cancels a queued or running export |
| `GET /api/exports/<id>/download/` | the file; supports `Range` so an interrupted download can resume |

Datasets: `notifications`, `lesson_progress`, `quiz_attempts`, `code_submissions`, `sandbox_logs`. Formats: `csv` (UTF-8, header row, CRLF) and `ndjson` (one JSON object per line). Users can only ever export their own rows. A user can have `EXPORT_MAX_ACTIVE_PER_USER` (2) exports queued or running at once; more get `429`.

Job statuses: `queued` -> `running` -> `completed` (downloadable until `expires_at`, then `expired`), or `failed` / `cancelled`. `progress_percent` is an estimate against the row count when the job was created.

CSV cells that start with `=`, `+`, `-` or `@` are prefixed with `'` so a spreadsheet does not run user-supplied text as a formula.

## How it keeps memory bounded

Rows are read `EXPORT_CHUNK_ROWS` (1000) at a time with keyset paging (`WHERE pk > last_pk ORDER BY pk LIMIT n`) and appended to the file, which is flushed and `fsync`ed after every chunk. Nothing but one chunk is ever held in memory, and a queue worker never builds the whole file. Downloads are streamed from disk in 64 KB blocks. An export larger than `EXPORT_MAX_BYTES` (512 MB) fails rather than filling the disk.

Keyset paging is also what makes resuming possible: "continue after primary key N" stays correct if rows were added or deleted in the meantime, which `OFFSET` paging does not.

## Checkpoints and resuming

The job row holds `checkpoint = {last_pk, rows, bytes}`, written only *after* a chunk is safely on disk. On every start the part file (`<id>.part`) is cut back to exactly `bytes`, and reading continues at `pk > last_pk`. The finished file is therefore identical, byte for byte, to what an uninterrupted run produces, whatever the moment the worker died:

| The worker died... | What the next run does |
|---|---|
| mid-chunk, or after writing a chunk but before saving its checkpoint | cuts the unconfirmed tail off the file and re-reads that chunk |
| right after saving a checkpoint | continues from it |
| after writing everything, before renaming the file | finds the part file complete and finishes |
| after renaming, before saying `completed` | sees the finished file (its size matches the checkpoint) and marks it `completed` |
| and the file is missing, shorter than the checkpoint, or a finished file has the wrong size | starts over from the beginning |

The tests kill the job at every checkpoint (before and after it is saved) and at both ends of the rename, for both formats, and compare the result with an uninterrupted export.

## Who may run a job (leases)

A worker claims a job with one conditional `UPDATE` that stores a random `lease_token` and a heartbeat; every checkpoint refreshes the heartbeat and is written only if the token still matches. A worker whose lease was taken (it was slow, or the sweep gave the job to another worker) stops at its next write without changing anything. A `running` job with no heartbeat for `EXPORT_LEASE_SECONDS` (300) can be claimed by another worker.

## Retry semantics

* **Transient errors** (database connection trouble, I/O errors, timeouts): the job goes back to `queued` with a backoff (60 s, 120 s, ...), **keeping its file and checkpoint**, and the next attempt resumes from there.
* **Permanent errors** (unknown dataset, file too large, bad data): the job is `failed` at once and its files are removed.
* A worker that dies counts as an attempt too. After `EXPORT_MAX_ATTEMPTS` (3) attempts the job is `failed` ("Gave up after repeated worker failures").
* Running `run_export_job` again for a finished job does nothing, so a re-delivered task is harmless.

## Cancellation

`POST .../cancel/` on a queued job cancels it immediately. On a running job it sets `cancel_requested`; the worker checks it before every chunk, stops, deletes the part file and marks the job `cancelled`. At most one chunk of extra work is done.

## Cleanup

`sweep_exports` (Celery beat, every 2 minutes) does the housekeeping:

* running jobs without a heartbeat go back to the queue (or fail when out of attempts);
* queued jobs that are due, or that nobody picked up, are queued again; a cancel request on a job that never started is applied;
* completed exports are deleted after `EXPORT_TTL_HOURS` (24) and marked `expired`;
* files of failed, cancelled and expired jobs are removed;
* files that belong to no job are removed once they are a day old. Only files whose names look like `<uuid>.part|csv|ndjson` are ever touched.

## Settings

| Setting | Default | |
|---|---|---|
| `EXPORT_ROOT` | `backend/export_files` | where files are written; keep it private and never serve it directly |
| `EXPORT_CHUNK_ROWS` | 1000 | rows per step (the memory bound) |
| `EXPORT_MAX_ATTEMPTS` | 3 | tries per job |
| `EXPORT_LEASE_SECONDS` | 300 | silence after which a worker is presumed dead |
| `EXPORT_MAX_BYTES` | 536870912 | largest export file |
| `EXPORT_TTL_HOURS` | 24 | download window |
| `EXPORT_MAX_ACTIVE_PER_USER` | 2 | concurrent exports per user |

## Adding a dataset

```python
from apps.data_exports.datasets import register_dataset

register_dataset("my_things", "My things", "myapp.Thing", owner_field="user")
```

The model needs an integer primary key and a field pointing at the owning user. Use `exclude=("secret_field",)` to leave columns out. Registration for the built-in datasets is in `register_default_datasets()`.

## Datasets for a personal-data (GDPR) request

A user can export their own data through `/api/exports/`, one dataset per job. Every dataset reads only rows owned by the requester, and secrets are never selected.

| Dataset | What it holds | Left out |
| --- | --- | --- |
| `account` | the user row (username, name, email, dates) | password hash, `is_staff`, `is_superuser` |
| `profile` | bio, links, timezone, avatar paths, preferences | stored GitHub/Google tokens, their lookup hashes, JWT version |
| `lesson_progress`, `quiz_attempts`, `daily_activity`, `certificates` | progress | |
| `notes` | notes (still encrypted as stored) | encryption IV |
| `code_submissions`, `sandbox_logs` | submissions and runs | |
| `journal_entries`, `weekly_reflections` | learning journal | |
| `notifications`, `organizations` | notifications, the user's own memberships | other members |

`GET /api/exports/documentation/` lists the exact columns and exclusions. Requests are idempotent (an active job for the same dataset and format is returned instead of a new one), limited by `EXPORT_MAX_ACTIVE_PER_USER`, size-capped by `EXPORT_MAX_BYTES`, and downloadable only by the owner until `expires_at` (24 hours).

### Audit

Each export writes `AuditEvent` rows (`resource_type="export_job"`, `extra.source="data_export"`) for `requested`, `completed`, `failed`, `cancelled` and `downloaded`. They hold the job id, dataset, format and counts, and no exported content, file names or contact details.

## Account deletion and purge

Deletion lives in `apps/accounts/deletion_service.py`.

1. `POST /api/auth/me/delete/` schedules deletion after a grace period (`DEFAULT_GRACE_PERIOD_DAYS`, 7). The account stays usable. `GET /api/auth/me/delete/preview/` shows the pending request, blocking dependencies (sole organization owner, active subscription), what is erased and what is retained. `POST /api/auth/me/delete/cancel/` cancels it.
2. The Celery beat entry `process-scheduled-account-deletions` (hourly) runs `process_scheduled_deletions`, which re-checks blocking dependencies and purges accounts whose grace period ended. It is idempotent, so a repeated or retried run is safe.
3. The purge reassigns comments and chat messages to the inactive `anonymous_contributor` user, detaches the actor from audit events (the events are retained), deletes API tokens and then deletes the user. Every foreign key that points at the user is followed by Django's deletion collector, so notes, progress, submissions, journal entries, export jobs and other rows that cascade are removed with it. `purge_footprint(user)` reports the row counts per model, and a test fails if a PROTECT relation to the user is ever added.
4. Audit: `scheduled`, `cancelled` and `purged` events are written with `resource_type="account_deletion_request"`. They have no actor, email, username or reason; they carry the request id and counts. The `purged` event is the lasting record, because the request row is removed with the account.

Retained on purpose: audit events (actor detached) and financial records, as listed by `get_retention_exceptions()`.

## Limits

* Files live on the local disk of the worker. With separate web and worker hosts, `EXPORT_ROOT` must be shared storage; an object-store backend is not included.
* Exports are one file per dataset; there is no combined archive.
* Tested on SQLite with a mocked queue. The worker-restart tests simulate a killed worker by raising `KeyboardInterrupt` inside the pipeline; they do not run a real Celery worker.

## Direct Streaming Raw Telemetry & Event Exports

For multi-gigabyte raw telemetry and domain event exports without materializing intermediate files on disk (`backend/apps/data_exports/streaming.py`):

| Endpoint | Scope | Formats |
|---|---|---|
| `GET /api/exports/stream/?dataset=<key>` | Authenticated (staff-only for platform telemetry & audit events; user-scoped otherwise) | `ndjson`, `csv` |
| `GET /api/exports/stream/<dataset_key>/` | Same dataset scoping (`domain_events`, `performance_samples`, `sandbox_logs`, `execution_violations`, `audit_events`, and registered datasets) | `ndjson`, `csv` |
| `GET /api/events/export/` | Domain events visible to the authenticated user | `ndjson`, `csv` |
| `GET /api/monitoring/telemetry/export/` | Admin-only raw `PerformanceSample` endpoint telemetry | `ndjson`, `csv` |

### Streaming Architecture

1. **Lazy Cursor Evaluation**: Queries use Django's `.iterator(chunk_size=1000)` (`STREAMING_EXPORT_CHUNK_SIZE`) with deterministic ordering so memory usage remains flat across multi-gigabyte tables.
2. **Chunked Formats via `StreamingHttpResponse`**:
   - `text/csv; charset=utf-8`: Streams UTF-8 rows with formula-injection protection.
   - `application/x-ndjson; charset=utf-8`: Streams deterministic newline-delimited JSON records.
   - Under ASGI, synchronous generators are adapted asynchronously via `_iterate_async`.
   - Headers disable buffering (`X-Accel-Buffering: no`) and advertise `Accept-Ranges: bytes` (which keeps `AdaptiveCompressionMiddleware` in identity mode so byte offsets stay invariant).
3. **HTTP `Range` Resume Support**: Supports `Range: bytes=start-end`, `bytes=start-`, and suffix `bytes=-N` (`206 Partial Content` / `416 Range Not Satisfiable`), plus optional keyset cursor `after_pk` and `since`/`until` timestamp filters.
4. **Streaming SHA-256 Checksum**: Incrementally digests streamed payload bytes and emits verification metadata both in the `Trailer` declaration (`X-Content-SHA256`, `X-Part-SHA256`, `X-Export-Byte-Count`, `X-Export-Row-Count`, plus `response.streaming_checksum`) and as a final metadata line:
   - **NDJSON**: `{"_meta":true,"type":"export_checksum","algorithm":"sha256","sha256":"...","rows":...,"bytes":...,"completed_at":"..."}`
   - **CSV**: `# checksum algorithm=sha256 sha256=... rows=... bytes=...`


# Progress Data Integrity Incident Playbook

Use this playbook when a learner reports missing, delayed, or duplicated
progress. It covers the progress buffer's dead-letter queue (DLQ); it is not a
general database repair procedure.

## 1. Triage and preserve evidence

Record when the issue occurred, the affected operation, the deployment version,
and whether other learners are affected. Check backend and worker logs around
that time. Do not copy usernames, email addresses, tokens, or raw request
payloads into shared incident notes.

Do not edit progress tables directly or replay a batch before reviewing the
affected records. Escalate a widespread or recurring issue to the backend
maintainer before attempting remediation.

## 2. Inspect progress buffer status

The following endpoints require an authenticated staff user:

- `GET /api/progress/buffer-metrics/` reports queue and pending-DLQ counts.
- `GET /api/progress/admin/progress-dlq/?status=pending` lists pending records.
  The list can also be filtered by `activity_type`, `user_id`, or `username`.

Treat the response as sensitive operational data. Share counts and sanitized
error details only.

## 3. Review and handle an individual DLQ record

From `backend/`, inspect one record with a dry run before replaying it:

```bash
python manage.py replay_buffered_progress_dlq \
  --id <record-id> --operator <operator-id> --dry-run
```

If the record is understood and safe to retry, replay that record:

```bash
python manage.py replay_buffered_progress_dlq \
  --id <record-id> --operator <operator-id>
```

The command requires `--operator`. To discard a record instead, provide a
specific reason:

```bash
python manage.py replay_buffered_progress_dlq \
  --id <record-id> --operator <operator-id> \
  --discard --reason "<reason>"
```

Do not use `--all` for an incident response unless a maintainer has reviewed
the records and explicitly approved a batch action. The command reports
individual failures; inspect its output and do not assume every selected
record was processed.

## 4. Verify and close

After handling a record, confirm its DLQ status and verify the corresponding
progress in the application. Check the backend and worker logs for repeat
failures. Record the action, operator, result, and any follow-up needed without
including personal data.

If progress remains inconsistent, stop further replay attempts and escalate
with sanitized logs, the record IDs, the deployment version, and the exact
commands run. Do not apply direct SQL updates as a workaround.

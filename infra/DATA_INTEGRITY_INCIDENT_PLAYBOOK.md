# Incident Response Playbook: Data Integrity Alerts (Progress & Leaderboard)

This playbook outlines the standard operating procedures for maintainers and on-call engineers when responding to suspected data integrity alerts, progress synchronization failures, or leaderboard score discrepancies across the platform.

The core principles of this playbook are:
1. **Zero-PII Exposure**: Diagnostic logs, public notices, and postmortems must never expose raw usernames, email addresses, personal identifiers, or unmasked authorization tokens.
2. **Evidence Preservation**: System state must be captured in read-only mode prior to any remediation or mutation.
3. **Safe Read-Only Checks**: Diagnostic queries must be isolated and read-only to avoid contention or accidental data modification.
4. **Correction Approval (Four-Eyes Principle)**: No data modification or DLQ replay may occur without two-person authorization and a mandatory dry-run review.
5. **Post-Incident Remediation & Prevention**: All corrective actions must write audit logs (`AuditEvent`) and implement preventive controls.

---

## 1. Trigger Conditions & Severity Classification

### 1.1 Alert Triggers

Investigate an incident whenever any of the following triggers fire:

| Alert / Trigger | Source | Meaning & Impact |
| --- | --- | --- |
| `ProgressPointsDriftDetected` | Prometheus / Alertmanager | Reconciliation job identified a mismatch between ledger events (`XPEvent`) and computed user aggregates (`LessonProgress`, `Issue`, `ChallengeCompletion`). |
| `LeaderboardMVSyncLagHigh` | Prometheus / Grafana | `progress_leaderboard_mv` refresh has not executed or has been blocked for > 15 minutes. |
| `ProgressDeadLetterQueueSurge` | Prometheus / Celery | `ProgressBufferDeadLetter` pending records exceeded threshold (> 50 in 5 minutes). |
| `CeleryQueueLagHigh` | Prometheus | Background task queue lag exceeds 500 tasks for > 5 minutes, causing asynchronous XP events to delay. |
| User Discrepancy Reports | Support Tickets / Community | Multiple users report lesson completion recorded without XP awarded, or unexpected drops in leaderboard rank. |

### 1.2 Severity Classification Matrix

| Severity Level | Criteria | Initial Response SLA | Escalation Target |
| --- | --- | --- | --- |
| **SEV-1 (Critical)** | Systemic data corruption; > 50 users affected; leaderboard standings scrambled platform-wide; financial reward/voucher ledger drift. | **< 15 minutes** | Incident Commander (IC), Lead Backend Engineer, Lead DevOps, Communications Officer. |
| **SEV-2 (High)** | Isolated or non-cascading drift; 5–50 users affected; batch DLQ failure during peak hours; leaderboard refresh failing but base progress intact. | **< 45 minutes** | On-Call Maintainer, Backend Specialist, Customer Support Lead. |
| **SEV-3 (Medium)** | Single-user edge-case drift; transient Redis cache mismatch (< 5m); dead-lettered item easily replayable; cosmetic rank display lag. | **< 4 hours** | Next Available Maintainer. |

---

## 2. Phase 1: Incident Roles & Initial Escalation

Upon confirming a SEV-1 or SEV-2 alert:

1. **Incident Commander (IC)**: Takes overall responsibility for coordinating response, approving remediation steps, and logging the incident timeline.
2. **Technical Investigator (Lead Backend / On-Call)**: Conducts read-only diagnostic checks, verifies data integrity, scripts dry-run corrections, and presents findings.
3. **Communications Lead (Support / Community)**: Manages internal messaging, user-facing status page updates, and user ticket templates without disclosing technical internals or user PII.

Initiate the incident bridge in Slack/Discord:
```text
Channel: #incident-data-integrity-YYYYMMDD
Topic: [SEV-1/2] Data Integrity Investigation - Progress & Leaderboard Sync
```

---

## 3. Phase 2: Evidence Preservation & PII Quarantine

> [!IMPORTANT]
> **Golden Rule**: Never mutate state, restart worker nodes without graceful termination, flush Redis caches, or purge tables before diagnostic snapshots are secured.

### 3.1 Strict PII Quarantine Rules

Before recording or attaching any queries or logs to incident tickets:
- **Never export or paste**: User email addresses, full names, IP addresses, session cookies, password hashes, or API authorization tokens.
- **Use Salted User Pseudonyms**:
  In shared tickets, channel logs, and postmortem documentation, mask user references using internal user primary keys or HMAC hashes:
  ```bash
  # Example pseudonym in incident notes:
  USER_ID=4812 -> "USER_REF_4812" or "sha256(user_4812)[:8]"
  ```
- **Redact Request Payloads**: If inspecting HTTP headers or `AuditEvent.extra["payload"]`, verify that sensitive authentication headers or personal fields are stripped.

### 3.2 Read-Only Evidence Collection

Execute the following commands from an operations terminal to preserve the current state:

#### Step 1: Snapshot Dead-Letter Queue & Failed Tasks
```bash
# Capture the count and metadata of pending dead-lettered progress updates
docker compose exec backend python manage.py shell -c "
from apps.progress.models import ProgressBufferDeadLetter
from django.db.models import Count

summary = ProgressBufferDeadLetter.objects.values('status', 'activity_type').annotate(count=Count('id'))
print('DLQ Summary:', list(summary))
" > /tmp/dlq_evidence_snapshot.txt
```

#### Step 2: Freeze Leaderboard Cache Snapshot
```bash
# Safely inspect the current cached leaderboard page without evicting keys
docker compose exec redis redis-cli GET leaderboard_page_1 | head -c 200 > /tmp/redis_leaderboard_page1.json
docker compose exec redis redis-cli TTL leaderboard_page_1 >> /tmp/redis_leaderboard_page1.json
```

#### Step 3: Record Celery & Worker Logs
```bash
# Capture worker logs for the preceding 60 minutes
docker compose logs --since=60m --tail=1000 worker > /tmp/worker_incident_logs.log
docker compose logs --since=60m --tail=500 backend > /tmp/backend_incident_logs.log
```

---

## 4. Phase 3: Safe Read-Only Investigation & Diagnostics

All diagnostic queries must run in read-only mode to prevent write contention, table lock escalation, or accidental row updates.

Connect to the PostgreSQL primary or read replica with read-only transaction semantics:
```sql
-- Always set the session to read-only before running diagnostic queries
BEGIN READ ONLY;
SET TRANSACTION READ ONLY;
```

### 4.1 Diagnostic Query 1: XP Ledger vs Aggregate Inconsistency

Check whether the total XP recorded in `XPEvent` differs from the sum of completed lessons, solved issues, and challenge bonuses for an affected user:

```sql
-- Run inside read-only transaction
WITH affected_user AS (
    SELECT 4812 AS user_id -- Replace with investigated user ID
),
computed_sources AS (
    SELECT
        (SELECT COALESCE(SUM(score), 0) 
         FROM progress_lessonprogress 
         WHERE user_id = u.user_id AND completed = TRUE) AS lesson_xp,
        (SELECT COALESCE(SUM(points + bonus_points), 0) 
         FROM dashboard_issue 
         WHERE assigned_to_id = u.user_id AND status = 'solved') AS issue_xp,
        (SELECT COALESCE(SUM(bonus_earned), 0) 
         FROM challenges_challengecompletion 
         WHERE user_id = u.user_id) AS challenge_xp
    FROM affected_user u
),
ledger_total AS (
    SELECT COALESCE(SUM(xp_delta), 0) AS total_ledger_xp
    FROM progress_xpevent
    WHERE user_id = (SELECT user_id FROM affected_user)
)
SELECT 
    (c.lesson_xp + c.issue_xp + c.challenge_xp) AS computed_total_xp,
    l.total_ledger_xp,
    ((c.lesson_xp + c.issue_xp + c.challenge_xp) - l.total_ledger_xp) AS xp_delta_drift
FROM computed_sources c, ledger_total l;
```

### 4.2 Diagnostic Query 2: Materialized View Standings vs Live Database

Verify if the `progress_leaderboard_mv` materialized view is stale compared to the live aggregate query:

```sql
-- Compare materialized view rank vs real-time computed score
SELECT 
    mv.user_id,
    mv.total_xp AS mv_recorded_xp,
    mv.rank AS mv_rank,
    live.live_xp,
    (live.live_xp - mv.total_xp) AS mv_lag_drift
FROM progress_leaderboard_mv mv
JOIN (
    SELECT 
        lp.user_id,
        COALESCE(SUM(lp.score), 0) AS live_xp
    FROM progress_lessonprogress lp
    WHERE lp.completed = TRUE
    GROUP BY lp.user_id
) live ON mv.user_id = live.user_id
WHERE mv.user_id = 4812; -- Replace with investigated user ID
```

### 4.3 Diagnostic Query 3: Dead-Letter Queue (DLQ) Inspection

Determine if user actions were rejected due to version collisions, lock timeouts, or serialization failures:

```sql
SELECT 
    id,
    user_id,
    activity_type,
    source_id,
    retry_count,
    status,
    error_message,
    created_at
FROM progress_progressbufferdeadletter
WHERE status = 'pending'
ORDER BY created_at DESC
LIMIT 50;
```

### 4.4 Diagnostic Query 4: Conflicting Version or Duplicate Submissions

Check if multiple `LessonProgress` records exist for the same lesson or if optimistic lock versions were bumped out of order:

```sql
SELECT 
    user_id,
    lesson_id,
    version,
    completed,
    score,
    attempt_count,
    updated_at
FROM progress_lessonprogress
WHERE user_id = 4812
ORDER BY updated_at DESC;
```

Exit the diagnostic session safely:
```sql
COMMIT;
```

---

## 5. Phase 4: Root Cause Classification

Match diagnostic symptoms against known failure modes:

| Root Cause Pattern | Symptoms | Primary Fix |
| --- | --- | --- |
| **Materialized View Desynchronization** | Aggregate XP in DB is correct, but public leaderboard shows old rank/points. Refresh cron failed or locked. | Concurrently refresh `progress_leaderboard_mv`. |
| **Buffer DLQ Backlog** | User completed lesson on frontend, but `LessonProgress` is missing or score is uncredited; rows present in `ProgressBufferDeadLetter`. | Dry-run and replay DLQ via management command with operator audit tag. |
| **Cache Stampede / Stale Redis Key** | DB queries show correct rank, but API `/api/dashboard/leaderboard/` returns stale JSON. | Invalidate specific `leaderboard_page_*` Redis keys. |
| **Asynchronous Worker Queue Lag** | Events are accumulating in Celery/Redis; timestamps show delay between user completion and task execution. | Scale workers, check worker heartbeats, clear stuck leases via reaper. |
| **Offline-First Sync Replay Collision** | User client was offline, submitted outdated version number, triggering optimistic lock rejection. | Review client delta in DLQ payload and apply idempotent merge. |

---

## 6. Phase 5: Incident Communications (Zero-PII)

> [!WARNING]
> All public and customer-facing messages must remain anonymous and factual. Never state "User @xyz's account was corrupted". Never expose database table names, SQL error messages, or internal infrastructure hostnames.

### 6.1 Status Page / Public Notice Template

Use for SEV-1 incidents affecting public leaderboard display:

```markdown
**Investigating** - Leaderboard Updates Temporarily Delayed
We are currently investigating an issue causing delays in leaderboard standings and progress point recalculation. 

All user learning activity, lesson submissions, and completed milestones continue to be securely recorded in real time. Leaderboard display rankings and score totals will automatically update once our sync processes finish reconciling. No learner progress has been lost.

Next update: [Within 30 minutes]
```

### 6.2 Customer Support Inquiry Response Template

Use when responding to user tickets inquiring about missing points or incorrect ranking:

```text
Hello,

Thank you for bringing this to our attention. 

Our engineering team is currently running a scheduled data reconciliation to ensure all completed lessons and experience points (XP) are fully aligned across our leaderboard services. 

Please be assured that your completed coursework and exercise submissions are safely recorded in our system. Your score and ranking will automatically reflect the correct totals as soon as the background sync completes. 

We appreciate your patience while we finalize this process.
```

### 6.3 Internal Channel Update Template

Post to `#incident-data-integrity` every 30 minutes during SEV-1/SEV-2:

```text
[INCIDENT STATUS UPDATE]
- Incident: Progress & Leaderboard Data Integrity
- Severity: SEV-2
- Current Status: Root cause identified (Materialized View refresh lock contention).
- Impact: 24 learner accounts affected by delayed leaderboard updates; base progress ledger intact.
- Next Actions: Running dry-run DLQ replay, followed by CONCURRENT REFRESH of progress_leaderboard_mv.
- ETA to Resolution: 20 minutes.
- IC: @incident-commander | Lead: @backend-oncall
```

---

## 7. Phase 6: Correction Approval & Remediation Procedures

### 7.1 The Four-Eyes Principle (Two-Person Approval)

Before any data-altering script or replay command is executed against production:
1. The **Technical Investigator** must prepare the command, execute a `--dry-run`, and present the stdout diff.
2. The **Incident Commander** or a **Senior Maintainer** must review and explicitly type `APPROVED: <command>` in the incident channel.
3. Every operation must include the operator's identity (`--operator="<maintainer_username>"`) to guarantee complete traceability in `AuditEvent`.

---

### 7.2 Remediation Procedure A: Replay Dead-Lettered Progress Records

When progress events were quarantined in `ProgressBufferDeadLetter`:

```bash
# Step 1: Run dry-run for pending DLQ records
docker compose exec backend python manage.py replay_buffered_progress_dlq \
  --all \
  --status=pending \
  --dry-run

# Step 2: Review dry-run output with Incident Commander and verify record IDs.

# Step 3: Execute replay with required operator audit flag
docker compose exec backend python manage.py replay_buffered_progress_dlq \
  --all \
  --status=pending \
  --operator="maintainer_github_username"
```

*Verification*: Check that processed records transition to `status='replayed'` and `replayed=True`.

---

### 7.3 Remediation Procedure B: Refresh Leaderboard Materialized View

When the leaderboard standings differ from live DB aggregates:

```bash
# Execute concurrent refresh (does not lock reads)
docker compose exec backend python manage.py refresh_leaderboard
```

If the standard command encounters lock wait timeouts or deadlocks:
```bash
# Connect to PostgreSQL and refresh with an explicit statement timeout
docker compose exec db psql -U postgres -d atelier -c "
SET statement_timeout = '120s';
REFRESH MATERIALIZED VIEW CONCURRENTLY progress_leaderboard_mv;
"
```

---

### 7.4 Remediation Procedure C: Invalidate Stale Leaderboard Cache

When the database is updated but Redis is serving cached stale pages:

```bash
# Step 1: Check active leaderboard cache keys
docker compose exec redis redis-cli KEYS "leaderboard_page_*"

# Step 2: Asynchronously unlink the affected keys (non-blocking)
docker compose exec redis redis-cli --scan --pattern "leaderboard_page_*" | xargs -r docker compose exec -T redis redis-cli UNLINK
```

---

### 7.5 Remediation Procedure D: Compensating XP Ledger Entry

If a learner's XP is missing due to a dropped non-retryable event, do **not** directly edit raw summary counters. Always write a compensating ledger entry via `XPEvent` and log an administrative audit event:

```python
# Execute in django shell or an audited management script
from django.db import transaction
from apps.progress.models import XPEvent, LessonProgress
from apps.audit.admin_events import record_admin_event
from django.contrib.auth import get_user_model

User = get_user_model()

def apply_compensating_xp(user_id, source_id, missing_xp, operator_username, correlation_id):
    with transaction.atomic():
        user = User.objects.select_for_update().get(id=user_id)
        
        # 1. Record the formal compensating XPEvent in ledger
        event = XPEvent.objects.create(
            user=user,
            source_type="lesson",
            source_id=source_id,
            base_points=missing_xp,
            multiplier=1.0,
            xp_delta=missing_xp,
        )
        
        # 2. Record administrative audit event with complete provenance
        record_admin_event(
            operation="progress.compensation_applied",
            action="created",
            target_type="progress.xpevent",
            target_id=event.id,
            request=None,
            payload={
                "user_id_hash": f"u_{user_id}",
                "amount": missing_xp,
                "reason": "data_integrity_incident_compensation",
                "operator": operator_username,
            },
            summary=f"Compensating XP event #{event.id} awarded to user #{user_id}",
        )
        print(f"Successfully applied {missing_xp} XP to user #{user_id}")
```

---

## 8. Phase 7: Post-Incident Follow-Up & Zero-PII Postmortem

Within 48 hours of resolving a SEV-1 or SEV-2 incident, the Technical Investigator must complete a Postmortem document.

### 8.1 Zero-PII Postmortem Template

```markdown
# Incident Postmortem: [INC-YYYYMMDD] Progress / Leaderboard Discrepancy

## Executive Summary
On [DATE] between [START_TIME UTC] and [END_TIME UTC], an issue occurred where [X] users experienced [discrepancy description]. No persistent data was lost. All records were reconciled.

## Severity
[SEV-1 / SEV-2]

## Impact
- Total User Accounts Impacted: [X]
- External Disruption Duration: [X hours / minutes]
- Data Loss: None (reconciled via ledger / DLQ)

## Timeline (All times in UTC)
- **14:02** - Prometheus alert `ProgressDeadLetterQueueSurge` fired.
- **14:08** - On-call engineer acknowledged alert; IC declared SEV-2 incident.
- **14:15** - Read-only diagnostics confirmed lock contention during materialized view refresh.
- **14:25** - Dry-run replay of DLQ submitted to IC; approved.
- **14:32** - Replay completed successfully; `progress_leaderboard_mv` refreshed concurrently.
- **14:40** - Verification queries returned zero drift. Incident downgraded and closed.

## Root Cause Analysis
[Technical description of trigger condition, e.g. concurrent batch job locking progress table].

## Corrective Actions & Preventative Items
1. [Engineering] Add automated drift detection Prometheus alert for `(Live XP - MV XP) > 0`.
2. [Database] Adjust `statement_timeout` and lock timeout for materialized view cron jobs.
3. [Worker] Implement exponential backoff for progress buffer optimistic locking retries.
```

---

## 9. Maintainer Verification & Health Check Checklist

Before declaring any data integrity incident closed, complete this verification checklist:

- [ ] **Diagnostic Re-check**: Re-run the read-only SQL queries from [Section 4](#4-phase-3-safe-read-only-investigation--diagnostics). Verify `xp_delta_drift = 0`.
- [ ] **DLQ Clear**: Verify `ProgressBufferDeadLetter.objects.filter(status='pending').count() == 0`.
- [ ] **MV Synchronized**: Verify `progress_leaderboard_mv` updated timestamp is recent and matches live totals.
- [ ] **Cache Freshness**: Verify `GET /api/dashboard/leaderboard/` returns fresh data matching database standings.
- [ ] **Audit Trail Validated**: Confirm that all remediation commands produced `AuditEvent` rows with non-empty `operator` or `actor`.
- [ ] **Status Page Resolved**: Update public status pages and notify Customer Support that reconciliation is complete.
- [ ] **PII Scrub**: Confirm no log files containing plaintext emails or user tokens were left in `/tmp` or attached to incident channels.

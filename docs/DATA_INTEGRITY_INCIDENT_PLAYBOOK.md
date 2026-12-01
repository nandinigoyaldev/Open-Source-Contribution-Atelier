# Data Integrity Incident Response Playbook

The authoritative maintainer playbook for investigating suspected progress or leaderboard inconsistencies is located in the `infra/` directory:

👉 **[infra/DATA_INTEGRITY_INCIDENT_PLAYBOOK.md](../infra/DATA_INTEGRITY_INCIDENT_PLAYBOOK.md)**

### Playbook Overview

- **Trigger Conditions & Severity Matrix**: SEV-1 to SEV-3 thresholds for progress drift, DLQ surges, and leaderboard lag.
- **Evidence Preservation**: Safe snapshots of dead-letter buffers, Redis keys, and task logs with zero user data exposure.
- **Safe Read-Only Checks**: Non-destructive SQL queries (`SET TRANSACTION READ ONLY`) comparing ledger events (`XPEvent`) against aggregate progress.
- **Zero-PII Communication Protocols**: Public status update and customer support templates masking all personal user identifiers.
- **Correction Approval (Four-Eyes Principle)**: Two-person approval and mandatory dry-run verification before replaying dead-lettered progress or applying ledger adjustments.
- **Post-Incident Follow-Up**: PII-safe root-cause analysis (RCA) template and long-term prevention controls.

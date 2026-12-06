# Notification retention

Ledger cleanup selects and locks bounded batches, preserving the original eligibility
query when deleting. On PostgreSQL, concurrent cleanups skip locked rows. SQLite uses
its normal transaction serialization; it does not emulate PostgreSQL row locks.

The default run examines at most 10,000 root rows. Use --max-rows and --batch-size
with purge_notification_ledger; both must be positive. --dry-run uses the same plan
and budget without deletion. The report separates direct attempts and attempts
cascaded by delivery deletion and reports whether eligible work remains. Cascaded
children count separately and can exceed the root-row budget.

Pending/digest-pending deliveries, claimed deliveries and deliveries with started
attempts are retained. A retained outbox row protects the matching recipient/key
receipt even when already dispatched: replaying that intent must remain deduplicated.
The periodic task purges the ledger before the outbox, so an expired receipt may
become eligible on the next pass after its outbox intent is removed.

Defaults and zero-day keep-forever settings remain unchanged. No migration or new
service is required. PostgreSQL multi-connection locking should also be checked in
CI; the local regression run uses SQLite.

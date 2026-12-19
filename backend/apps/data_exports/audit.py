"""
Audit trail for data exports.

Every request, completion, failure, cancellation and download of an export is written to the
audit log. The events carry the job id, dataset and format, and counts. They never carry exported
content, file names or contact details. Recording must never break an export, so failures are
logged and swallowed (the same contract as ``apps.audit.security_events``).
"""

import logging
from typing import Any, Optional

from apps.audit.admin_events import write_event
from apps.audit.models import AuditEvent

logger = logging.getLogger(__name__)

SOURCE = "data_export"
TARGET_TYPE = "export_job"


def record_export_event(job, operation: str, **details: Any) -> Optional[AuditEvent]:
    """Write one event for ``job``. ``operation`` is e.g. ``requested`` or ``downloaded``."""
    try:
        return write_event(
            action=AuditEvent.ACTION_CREATED,
            target_type=TARGET_TYPE,
            target_id=job.id,
            request_id="",
            extra={
                "source": SOURCE,
                "operation": operation,
                "payload": {
                    "dataset": job.dataset,
                    "format": job.file_format,
                    **details,
                },
            },
            actor=job.user,
        )
    except Exception:
        logger.exception("Could not audit export %s (%s)", job.id, operation)
        return None

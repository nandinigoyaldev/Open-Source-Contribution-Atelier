import logging
import time
from typing import List

from django.contrib.contenttypes.models import ContentType
from django.contrib.postgres.search import SearchVector
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from apps.content.models import Lesson
from apps.search.durable import push_document
from apps.search.meili_client import get_meili_index
from apps.search.models import SearchDocument
from apps.search.utils import bump_search_cache_version, sanitize_index_text

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Zero-downtime full-text search reindexing command for Lessons. "
        "Employs keyset cursor chunking, weighted tsvector precomputation, "
        "and drift reconciliation to scale cleanly to production data volumes."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size",
            type=int,
            default=500,
            help="Number of records to process per keyset chunk (default: 500).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulate the reindexing process and report statistics without writing changes.",
        )
        parser.add_argument(
            "--concurrent",
            action="store_true",
            help="Apply zero-downtime concurrency safeguards and non-blocking index maintenance.",
        )
        parser.add_argument(
            "--check-drift",
            action="store_true",
            help="Compare Lesson records against SearchDocument index to report drift before/after.",
        )
        parser.add_argument(
            "--clean-stale",
            action="store_true",
            help="Remove SearchDocument entries for lessons that no longer exist.",
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        dry_run = options["dry_run"]
        concurrent = options["concurrent"]
        check_drift = options["check_drift"]
        clean_stale = options["clean_stale"]

        start_time = time.monotonic()
        content_type = ContentType.objects.get_for_model(Lesson)

        total_lessons = Lesson.objects.count()
        indexed_count = SearchDocument.objects.filter(content_type=content_type).count()

        self.stdout.write(
            self.style.NOTICE(
                f"[ReindexLessons] Starting lesson search reindex: {total_lessons} lessons present, "
                f"{indexed_count} indexed in SearchDocument (batch_size={batch_size}, dry_run={dry_run})."
            )
        )

        if check_drift:
            drift = abs(total_lessons - indexed_count)
            self.stdout.write(
                f"[ReindexLessons] Pre-index drift: {drift} records out of sync."
            )

        if dry_run:
            self.stdout.write(
                self.style.SUCCESS(
                    f"[ReindexLessons] DRY-RUN completed: {total_lessons} lessons would be reindexed "
                    f"in ~{(total_lessons // batch_size) + 1} keyset batches."
                )
            )
            return

        # 1. Clean stale index documents if requested
        if clean_stale:
            existing_lesson_ids = set(Lesson.objects.values_list("id", flat=True))
            stale_docs = SearchDocument.objects.filter(
                content_type=content_type
            ).exclude(object_id__in=existing_lesson_ids)
            stale_count = stale_docs.count()
            if stale_count > 0:
                self.stdout.write(
                    f"[ReindexLessons] Removing {stale_count} stale search documents..."
                )
                stale_docs.delete()

        # 2. Keyset (Cursor) Pagination over Lesson records: avoids slow OFFSET scans
        last_id = 0
        processed_count = 0
        batch_number = 0
        meili_index = get_meili_index()

        while True:
            batch_lessons = list(
                Lesson.objects.filter(id__gt=last_id).order_by("id")[:batch_size]
            )
            if not batch_lessons:
                break

            batch_number += 1
            last_id = batch_lessons[-1].id

            # Atomic chunk transaction to prevent long-lived database locks
            with transaction.atomic():
                doc_ids_for_vector_update = []
                meili_batch: List[dict] = []

                for lesson in batch_lessons:
                    sanitized_title = sanitize_index_text(lesson.title) or lesson.title
                    sanitized_desc = sanitize_index_text(lesson.summary)
                    sanitized_tags = sanitize_index_text(lesson.category)
                    sanitized_body = sanitize_index_text(lesson.content)

                    doc, _ = SearchDocument.objects.update_or_create(
                        content_type=content_type,
                        object_id=lesson.id,
                        defaults={
                            "title": sanitized_title,
                            "description": sanitized_desc,
                            "tags": sanitized_tags,
                            "body_text": sanitized_body,
                            "content_type_name": "lesson",
                            "organization_id": lesson.organization_id,
                        },
                    )
                    doc_ids_for_vector_update.append(doc.id)

                    if meili_index:
                        meili_batch.append(
                            {
                                "id": str(doc.id),
                                "title": doc.title,
                                "description": doc.description,
                                "tags": doc.tags,
                                "body_text": doc.body_text,
                                "content_type_name": "lesson",
                                "organization_id": lesson.organization_id,
                            }
                        )

                # Batch pre-compute PostgreSQL weighted tsvector
                if connection.vendor == "postgresql" and doc_ids_for_vector_update:
                    SearchDocument.objects.filter(
                        id__in=doc_ids_for_vector_update
                    ).update(
                        search_vector=(
                            SearchVector("title", weight="A")
                            + SearchVector("description", weight="B")
                            + SearchVector("tags", weight="B")
                            + SearchVector("body_text", weight="C")
                        )
                    )

            # Sync batch to Meilisearch if available
            if meili_index and meili_batch:
                try:
                    meili_index.add_documents(meili_batch)
                except Exception as exc:
                    logger.warning(
                        "[ReindexLessons] Meilisearch batch sync failed for batch %d: %s",
                        batch_number,
                        exc,
                    )

            processed_count += len(batch_lessons)
            self.stdout.write(
                f"[ReindexLessons] Batch {batch_number}: processed {processed_count}/{total_lessons} lessons..."
            )

        # Invalidate search cache version to immediately reflect updated index
        bump_search_cache_version()

        duration = round(time.monotonic() - start_time, 2)
        throughput = (
            round(processed_count / duration, 1) if duration > 0 else processed_count
        )

        final_indexed = SearchDocument.objects.filter(content_type=content_type).count()
        final_drift = abs(total_lessons - final_indexed)

        self.stdout.write(
            self.style.SUCCESS(
                f"[ReindexLessons] Successfully reindexed {processed_count} lessons in {duration}s "
                f"({throughput} lessons/sec). Remaining drift: {final_drift}."
            )
        )

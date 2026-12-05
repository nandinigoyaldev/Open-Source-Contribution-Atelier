"""Per-item bulk upsert service for user-owned lesson progress records."""

from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone
from django_q.tasks import async_task

from apps.content.models import Lesson
from apps.progress.models import (
    LessonProgress,
    LessonProgressSync,
    XPEvent,
    XPMultiplierEvent,
)
from apps.progress.serializers import (
    BulkProgressMeItemSerializer,
    LessonProgressSerializer,
)
from apps.progress.services.milestone_track_service import MilestoneTrackService
from apps.progress.services.progress_versioning import (
    CONFLICT,
    NOOP,
    VERSION_CONFLICT_CODE,
    apply_write,
    conflict_payload,
    decide_write,
)

_Lessons: Any = Lesson._default_manager
_Progress: Any = LessonProgress._default_manager
_Sync: Any = LessonProgressSync._default_manager
_XP: Any = XPEvent._default_manager
_atomic: Any = transaction.atomic


@dataclass
class _ValidatedItem:
    index: int
    lesson_slug: str
    score: int
    completed: bool
    expected_version: int | None
    client_timestamp_ms: int | None
    idempotency_key: str | None


def _error_result(
    index: int,
    lesson_slug: Any,
    http_status: int,
    code: str,
    error: str,
    *,
    errors: Any = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "index": index,
        "lesson_slug": lesson_slug if isinstance(lesson_slug, str) else None,
        "status": "error",
        "ok": False,
        "http_status": http_status,
        "code": code,
        "error": error,
    }
    if idempotency_key is not None:
        payload["idempotency_key"] = idempotency_key
    if errors is not None:
        payload["errors"] = errors
    return payload


def _can_user_access_lesson(lesson: Any, user_org: Any) -> bool:
    """Return True if the lesson is public or belongs to the user's organization."""
    if lesson.organization is None:
        return True
    return user_org is not None and lesson.organization.name == user_org.name


def _validate_raw_item(
    index: int, raw_item: Any, user: Any
) -> tuple[_ValidatedItem | None, dict[str, Any] | None]:
    if not isinstance(raw_item, dict):
        return None, _error_result(
            index, None, 400, "validation_error", "Each item must be a JSON object."
        )

    raw_slug = raw_item.get("lesson_slug")
    raw_key = raw_item.get("idempotency_key")
    key_for_err = raw_key if isinstance(raw_key, str) else None

    for owner_field in ("user", "user_id"):
        owner_val = raw_item.get(owner_field)
        if owner_val is not None and str(owner_val) != str(user.id):
            return None, _error_result(
                index,
                raw_slug,
                403,
                "ownership_error",
                "Cannot modify lesson progress owned by another user.",
                idempotency_key=key_for_err,
            )

    serializer = BulkProgressMeItemSerializer(data=raw_item)
    if not serializer.is_valid():
        return None, _error_result(
            index,
            raw_slug,
            400,
            "validation_error",
            "Invalid progress record.",
            errors=serializer.errors,
            idempotency_key=key_for_err,
        )

    data: dict[str, Any] = serializer.validated_data  # type: ignore[assignment]
    return (
        _ValidatedItem(
            index=index,
            lesson_slug=data["lesson_slug"],
            score=data.get("score", 100),
            completed=data.get("completed", True),
            expected_version=data.get("expected_version"),
            client_timestamp_ms=data.get("client_timestamp"),
            idempotency_key=data.get("idempotency_key") or None,
        ),
        None,
    )


def _build_sync_record(
    user: Any, lesson: Any, progress: Any, item: _ValidatedItem, now: Any
) -> LessonProgressSync:
    return LessonProgressSync(
        user=user,
        lesson=lesson,
        idempotency_key=item.idempotency_key,
        completed=progress.completed,
        base_score=progress.base_score,
        multiplier_applied=progress.multiplier_applied,
        score=progress.score,
        client_timestamp_ms=item.client_timestamp_ms,
        server_updated_at=now,
    )


def _duplicate_result(
    item: _ValidatedItem, progress: Any, *, idempotency_replay: bool
) -> dict[str, Any]:
    return {
        "index": item.index,
        "lesson_slug": item.lesson_slug,
        "status": "duplicate",
        "ok": True,
        "http_status": 200,
        "idempotency_key": item.idempotency_key,
        "idempotency_replay": idempotency_replay,
        "progress": LessonProgressSerializer(progress).data if progress else None,
    }


def _upsert_existing_progress(
    user: Any,
    user_org: Any,
    lesson: Any,
    prog: Any,
    item: _ValidatedItem,
    multiplier: float,
    now: Any,
    seen_sync_keys: set[tuple[int, str]],
    xp_events: list[XPEvent],
    sync_rows: list[LessonProgressSync],
) -> dict[str, Any]:
    prog.lesson = lesson
    decision = decide_write(
        prog, item.score, item.completed, multiplier, item.expected_version
    )
    if decision.outcome == CONFLICT:
        return {
            "index": item.index,
            "lesson_slug": item.lesson_slug,
            "status": "conflict",
            "ok": False,
            "http_status": 409,
            "idempotency_key": item.idempotency_key,
            "code": VERSION_CONFLICT_CODE,
            "error": "This lesson's progress changed since this client last read it.",
            "current": conflict_payload(prog, item.expected_version),
        }

    if decision.outcome == NOOP:
        if item.idempotency_key:
            sync_rows.append(_build_sync_record(user, lesson, prog, item, now))
            seen_sync_keys.add((lesson.id, item.idempotency_key))
        return _duplicate_result(item, prog, idempotency_replay=False)

    xp_delta = apply_write(prog, decision)
    prog.organization = user_org
    prog.save(
        update_fields=[
            "completed",
            "base_score",
            "multiplier_applied",
            "score",
            "organization",
            "version",
            "updated_at",
        ]
    )
    if xp_delta != 0:
        xp_events.append(
            XPEvent(
                user=user,
                source_type="lesson",
                source_id=lesson.id,
                base_points=decision.base_score,
                multiplier=decision.multiplier,
                xp_delta=xp_delta,
            )
        )
    if item.idempotency_key:
        sync_rows.append(_build_sync_record(user, lesson, prog, item, now))
        seen_sync_keys.add((lesson.id, item.idempotency_key))

    return {
        "index": item.index,
        "lesson_slug": item.lesson_slug,
        "status": "updated",
        "ok": True,
        "http_status": 200,
        "idempotency_key": item.idempotency_key,
        "idempotency_replay": False,
        "progress": LessonProgressSerializer(prog).data,
    }


def _build_summary(results: list[dict[str, Any]]) -> dict[str, int]:
    counts = {
        "created": 0,
        "updated": 0,
        "duplicate": 0,
        "conflict": 0,
        "error": 0,
    }
    for result in results:
        counts[result["status"]] += 1
    return {
        "total": len(results),
        "succeeded": counts["created"] + counts["updated"] + counts["duplicate"],
        "created": counts["created"],
        "updated": counts["updated"],
        "duplicate": counts["duplicate"],
        "failed": counts["conflict"] + counts["error"],
        "conflicts": counts["conflict"],
    }


def bulk_upsert_user_progress(user: Any, raw_items: list[Any]) -> dict[str, Any]:
    """Upsert a bounded batch of lesson progress records for ``user`` in one transaction.

    Validates payload ownership and lesson access per item so invalid or
    inaccessible items fail individually without aborting valid items in the batch.
    """
    results_by_index: dict[int, dict[str, Any]] = {}
    valid_items: list[_ValidatedItem] = []

    for idx, raw_item in enumerate(raw_items):
        validated, err = _validate_raw_item(idx, raw_item, user)
        if err is not None:
            results_by_index[idx] = err
        elif validated is not None:
            valid_items.append(validated)

    user_org = getattr(user, "organization", None)

    with _atomic():
        if valid_items:
            slugs = sorted({item.lesson_slug for item in valid_items})
            lessons_by_slug: dict[str, Any] = {
                lesson.slug: lesson
                for lesson in _Lessons.select_related("organization").filter(
                    slug__in=slugs
                )
            }

            accessible_items: list[tuple[_ValidatedItem, Any]] = []
            accessible_lesson_ids: set[int] = set()

            for item in valid_items:
                lesson = lessons_by_slug.get(item.lesson_slug)
                if lesson is None:
                    results_by_index[item.index] = _error_result(
                        item.index,
                        item.lesson_slug,
                        404,
                        "lesson_not_found",
                        f"Lesson '{item.lesson_slug}' was not found.",
                        idempotency_key=item.idempotency_key,
                    )
                    continue
                if not _can_user_access_lesson(lesson, user_org):
                    results_by_index[item.index] = _error_result(
                        item.index,
                        item.lesson_slug,
                        403,
                        "lesson_not_accessible",
                        "You do not have access to this lesson.",
                        idempotency_key=item.idempotency_key,
                    )
                    continue
                accessible_items.append((item, lesson))
                accessible_lesson_ids.add(lesson.id)

            if accessible_items:
                progress_by_lesson_id: dict[int, Any] = {
                    prog.lesson_id: prog
                    for prog in _Progress.select_for_update()
                    .filter(user=user, lesson_id__in=sorted(accessible_lesson_ids))
                    .order_by("lesson_id")
                }

                supplied_keys = {
                    item.idempotency_key
                    for item, _ in accessible_items
                    if item.idempotency_key
                }
                seen_sync_keys: set[tuple[int, str]] = (
                    set(
                        _Sync.filter(
                            user=user,
                            lesson_id__in=accessible_lesson_ids,
                            idempotency_key__in=supplied_keys,
                        ).values_list("lesson_id", "idempotency_key")
                    )
                    if supplied_keys
                    else set()
                )

                season_mult = MilestoneTrackService.get_active_season_multiplier(
                    user, "lesson"
                )
                multiplier = XPMultiplierEvent.get_active_multiplier() * season_mult
                now = timezone.now()
                xp_events: list[XPEvent] = []
                sync_rows: list[LessonProgressSync] = []
                any_applied = False

                for item, lesson in accessible_items:
                    if (
                        item.idempotency_key
                        and (lesson.id, item.idempotency_key) in seen_sync_keys
                    ):
                        results_by_index[item.index] = _duplicate_result(
                            item,
                            progress_by_lesson_id.get(lesson.id),
                            idempotency_replay=True,
                        )
                        continue

                    prog = progress_by_lesson_id.get(lesson.id)
                    if prog is None:
                        try:
                            with _atomic():
                                prog = _Progress.create(
                                    user=user,
                                    lesson=lesson,
                                    organization=user_org,
                                    completed=item.completed,
                                    base_score=item.score,
                                    multiplier_applied=multiplier,
                                    score=int(item.score * multiplier),
                                )
                        except IntegrityError:
                            prog = _Progress.select_for_update().get(
                                user=user, lesson=lesson
                            )
                            progress_by_lesson_id[lesson.id] = prog
                            if (
                                item.idempotency_key
                                and _Sync.filter(
                                    user=user,
                                    lesson=lesson,
                                    idempotency_key=item.idempotency_key,
                                ).exists()
                            ):
                                seen_sync_keys.add((lesson.id, item.idempotency_key))
                                results_by_index[item.index] = _duplicate_result(
                                    item, prog, idempotency_replay=True
                                )
                                continue
                        else:
                            progress_by_lesson_id[lesson.id] = prog
                            if prog.score != 0:
                                xp_events.append(
                                    XPEvent(
                                        user=user,
                                        source_type="lesson",
                                        source_id=lesson.id,
                                        base_points=item.score,
                                        multiplier=multiplier,
                                        xp_delta=prog.score,
                                    )
                                )
                            if item.idempotency_key:
                                sync_rows.append(
                                    _build_sync_record(user, lesson, prog, item, now)
                                )
                                seen_sync_keys.add((lesson.id, item.idempotency_key))
                            any_applied = True
                            results_by_index[item.index] = {
                                "index": item.index,
                                "lesson_slug": item.lesson_slug,
                                "status": "created",
                                "ok": True,
                                "http_status": 201,
                                "idempotency_key": item.idempotency_key,
                                "idempotency_replay": False,
                                "progress": LessonProgressSerializer(prog).data,
                            }
                            continue

                    res = _upsert_existing_progress(
                        user,
                        user_org,
                        lesson,
                        prog,
                        item,
                        multiplier,
                        now,
                        seen_sync_keys,
                        xp_events,
                        sync_rows,
                    )
                    if res["status"] == "updated":
                        any_applied = True
                    results_by_index[item.index] = res

                if xp_events:
                    _XP.bulk_create(xp_events)
                if sync_rows:
                    _Sync.bulk_create(sync_rows, ignore_conflicts=True)
                if any_applied:
                    transaction.on_commit(
                        lambda: async_task(
                            "apps.progress.tasks.evaluate_user_badges_task", user.id
                        )
                    )

    ordered_results = [results_by_index[i] for i in range(len(raw_items))]
    return {
        "results": ordered_results,
        "summary": _build_summary(ordered_results),
    }

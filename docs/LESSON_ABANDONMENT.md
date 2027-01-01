# Lesson abandonment report

Shows curriculum authors the lesson sections where learners stop, so they can
find confusing material. Staff accounts can open it at
`/admin/lesson-abandonment` (linked from Content Studio as
"Lesson drop-off report").

## What counts

- A lesson's sections are its introduction and each `##` heading (or each `###` heading in a lesson with no `##`).
- A learner has **left** a lesson when it is not completed and there has been no
  activity for 30 minutes. Coming back removes them from that count.
- The report shows the furthest section each of those learners reached.
- When a lesson's number of sections changes, the report covers the shape most
  learners have seen.

The report lists both the bundled lessons and the ones stored in the database.

## Privacy

- Stored per learner and lesson: the furthest section number, the number of
  sections, whether it was completed, and the time of the last activity.
- Text typed into exercises is never sent.
- The report has totals only. A lesson with fewer than 5 learners shows nothing,
  and a section where 1 to 4 learners stopped shows "Fewer than 5".
- Deleting an account deletes its rows.
- Comparing reports taken at different times can still hint at single learners
  in small cohorts. Treat the report as internal to curriculum authors.

## API

| Method and path | Who | Purpose |
|---|---|---|
| `POST /api/learning-analytics/lesson-reach/` | Signed-in learner | Body: `lesson_slug`, `step` (from 0), `step_count`, `completed` |
| `GET /api/learning-analytics/lesson-abandonment/<slug>/` | Staff | Aggregate report for one lesson |

The thresholds are `INACTIVITY_TIMEOUT` and `MIN_GROUP_SIZE` in
`backend/apps/learning_analytics/abandonment.py`.

## Limits

- Lessons over 100 KB use the virtualized renderer, where section tracking is
  approximate.
- Reports from a device that is offline are dropped, not queued.

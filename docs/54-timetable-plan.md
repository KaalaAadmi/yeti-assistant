# Prompt 54: keep the bus and Luas timetable fresh

## Design

- One worker job, `timetable_tick` (every 10 s), replaces the Monday job and the start-up catch-up.
  It checks when: the button was pressed, nothing was ever checked, the last check is before the
  latest 03:30 Dublin, the stops differ from the last attempt, or a failure is an hour old
  (six retries).
- State is one row, `tfi_check` (migration 31): request, run, result, failures, ETag,
  Last-Modified, checksum, the stops used, the feed's version and date.
- One run at a time: a Postgres advisory lock. A run is counted as failed until it ends well, so a
  killed worker is retried hourly and not in a loop.
- Conditional request only when the stops are those of the loaded file. A 200 with the same
  checksum is not unpacked.
- Service days kept: 366, not 10. An unchanged file is never unpacked again, so 10 would run out.
- The stops are the union of everyone's saved commute and the owner's, so a change by anyone counts.
- The swap is `PgTimetable.replace`, already one transaction.
- `GET /v1/system` gains `timetable`; `POST /v1/system/timetable/refresh` (owner, Tailscale only).

## Steps (test first)

- [x] `tfi.py`: conditional `fetch_zip`, feed version and date
- [x] migration, `timetable.py`: due, check, stores
- [x] jobs and worker: the tick; remove the Monday job and catch-up
- [x] API, network list, OpenAPI and client types
- [x] web and phone System screens
- [x] HOME-TESTS 2.1, PROGRESS, `.env.example`
- [x] suites, review, Ponytail, push, CI

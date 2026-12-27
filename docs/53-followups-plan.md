# Plan: the three follow-ups (prompt 53)

Starting commit: 96861f5.

- [x] Timetable: a background task beside the worker's jobs. Fetch once if none or over 8 days old;
      wait (not give up) while there is no owner or `tfi` is not live. Tests first. HOME-TESTS 1.9, 2.1.
- [x] README phone signal: `person` in payload and `data:`. A test compares payload keys with `data:`
      keys. Runbook's workaround sentence removed.
- [x] CI: an `apps` job (web, phone, API client) that `images` needs; the workflow test finds every
      `package.json` with a test script. Proved from a clean clone first.
- [ ] PROGRESS.md, ponytail review, code review, push, CI green.

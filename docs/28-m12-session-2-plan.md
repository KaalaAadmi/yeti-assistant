# Milestone 12 Session 2 Implementation Plan

Plan for completing Milestone 12: Phone app session 1 leftovers, device key approval security, push notifications, notification action buttons, and internal build readiness.

## 1. Subsystems and Architecture

### A. Device Approval Security & Lifecycle (Part A2)
- **Status lifecycle:** `devices.status` is `pending`, `active`, or `removed`.
- Only an `active` key can sign challenges for approvals.
- **Registration:**
  - A new device key starts `pending`.
  - It creates an approval of kind `add_device` (`category: "own"`, summary: `"Use a new iPhone for approvals?"` or `"Use a new Android phone for approvals?"`).
  - Action stored: `{"server": "devices", "tool": "activate", "input": {"device_id": str(device_id), "old_device_id": str(old_device_id) if old_device_id else None}}`.
  - Only that person's existing passkey or another `active` phone key can decide `add_device`. Discord, dev headers, service tokens, or other users are rejected.
  - **First Method Exception:** If a person has 0 passkeys and 0 active phones, and registers within 10 minutes of sign-in (`auth_time`), the key activates immediately (`active`). After 10 minutes, it remains `pending`.
  - **Replacement:** The existing active key remains `active` while the new key is `pending`. Once the new key is approved and activated, the old key transitions to `removed`.
  - **Announcements:** Every addition and removal is announced via web notices, Discord DM (if linked), and push (if active devices exist).
  - **Source of truth:** The `devices` table with `devices.approval_pubkey` is the sole source of truth (the milestone 2 seam, updated in migration 22/23).

### B. Push Notifications via APNs (Part B1 & B2)
- **Core APNs sender:**
  - `PushSender` protocol in `yeti/push.py` with `FakePushSender` for tests and `ApnsPushSender` using HTTP/2 token auth (`.p8` key, key id, team id, bundle id).
  - Outbox kind `push` with retries, backoff, and 410 Unregistered handling (clears device push token).
  - **Zero content rule:** Fixed body text per notice kind:
    - `approval`: `"Something needs your approval"`
    - `reminder`: `"Reminder"`
    - `morning`: `"Your morning brief is ready"`
    - `night_checkin`: `"Office or home tomorrow?"`
    - `running_late`: `"You're running late"`
    - `device_announcement`: `"A new iPhone was added for approvals. Not you? Remove it in Settings."`
  - Push payload carries only `notice_id`, `kind`, and `badge` (count of pending approvals).
- **Notification Action Buttons:**
  - `reminder`: `Done`, `In 1 hour`
  - `night_checkin`: `Office`, `Home`, `Off`
  - `running_late`: `Go in`, `Work from home`
  - All require device unlock (`isAuthenticationRequired: true`).
  - Approvals have no buttons (tapping opens the sheet).
- **Notice Action Endpoint:**
  - `POST /v1/notices/{id}/actions/{action}`: Idempotent (acts once), only the owner can act, refuses actions on approval notices.
- **Routing:**
  - Directs notices according to user settings (`iphone`, `discord`, or `both`). Approvals always route to phone + web.

### C. UI Screens (Mobile & Web)
- **Mobile Approvals Sheet:** Displays summary, Device row, Action row, screenshot (if any), expiry countdown.
- **Mobile Settings:**
  - "This iPhone": Status ("Active", "Waiting for approval from your web app", "Not registered") + registered phones list with Remove button.
  - "Notices": Preferences per notice kind (iPhone / Discord / Both) + "Send a test notice" button.
  - "Address", "Mornings", "Calendars", "Location sharing".
- **Mobile Notice In-App Banners:** In foreground, drops from top, max 3, swipe up to dismiss.
- **Web Settings:**
  - "Devices and passkeys": Phones list with Remove button.
  - "Notices": Preferences per notice kind.
- **Web People:**
  - Registered phones list per person with Remove button for Arnav.

---

## 2. Database Migrations

Migration `20250101000023_device_approval_and_push.sql`:
- `ALTER TABLE devices ADD COLUMN status text NOT NULL DEFAULT 'active' CHECK (status IN ('pending','active','removed'));`
- `ALTER TABLE devices ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();`
- Drop `devices_one_phone_key` and add:
  `CREATE UNIQUE INDEX devices_one_active_phone_key ON devices (user_id, platform) WHERE platform IN ('ios','android') AND status = 'active';`
- Create `notice_settings` table:
  `CREATE TABLE notice_settings ( user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE, kind text NOT NULL, channel text NOT NULL CHECK (channel IN ('phone','discord','both')), PRIMARY KEY (user_id, kind) );`
- Add `notices` / `notice_actions` table for tracking notification actions and single-use idempotency.

---

## 3. Execution Sequence

1. Database migration 23 (device status, notice settings, notice actions).
2. Core backend:
   - Device keys approval and first-method window logic in `core/yeti/device_keys.py`.
   - `add_device` action handler in `core/yeti/approvals.py` & `main.py`.
   - Push sender interface, APNs payload formatting, and notice actions in `core/yeti/push.py`, `core/yeti/outbox.py`, and `core/yeti/main.py`.
   - Notice settings routes `GET`, `PATCH` and `PUT /v1/notices/settings`, and `POST /v1/notices/test` (as built).
   - Core mutation tests in `tests/test_device_approval.py`, `tests/test_push.py` and `tests/test_push_pg.py` (as built).
3. Mobile app:
   - Native Orb verification.
   - Approvals sheet showing Device, Action, screenshot, expiry.
   - Settings screen with This iPhone, Notices, Address, Mornings, Calendars, Location.
   - In-app notification banner (`InAppNotices`) & push token registration.
   - (Dropped: Maestro installed, so no gallery route was built.)
4. Web app:
   - Settings -> Devices and passkeys, Notices.
   - People -> phones list per person.
   - Web unit tests.
5. Maestro E2E test flows in `apps/mobile/e2e/`.
6. Update documentation: `QUESTIONS.md` (Q44, Q45, Q46), `HOME-TESTS.md` (section 8 update and section 9 addition), `PROGRESS.md`.
7. Full suite verification and final report.

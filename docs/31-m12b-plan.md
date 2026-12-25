# Milestone 12b Plan: Everything in Both Apps

Milestone 12b brings every P0 feature into both the mobile app and web app according to `docs/design/DESIGN.md` section 11.

Done when: every feature in `docs/design/DESIGN.md` section 11 that the P0 build covers works in both apps, to its design.

---

## Session Breakdown and "Done When"

### Session 1: Phone Parity (Current Session)
Bring all existing core P0 features to the mobile app with screens matching `docs/design/ios-source/`.
- **Done when:**
  - Tab bar: Chat, Today, Approvals, Home, More.
  - Today: Brief, leave-by with legs, office week with "Mark a day off", weather, coming up, night-before question, loading state, running late card.
  - Home: Rooms and devices user may control, scenes, lock with approval, private rooms hidden, role variants.
  - More: Hub linking to all existing sub-screens.
  - Lists, Reminders (with timers), Notes and note viewer, Memory with Forget.
  - Media: Requests and state, low-space list for owner.
  - People & Person detail: Roles, grants, phones, remove (invites deferred to Session 5).
  - History, Proposals, Connectors.
  - Settings: Discord link page, Voice & skills (quiet mode / skills toggles if available).
  - Every screen has Jest tests (including role access differences), Maestro flows, and screenshot in `docs/design/built/`.

### Session 2: Web App Restyled & API Client Migration
Restyle the Next.js web app to match the design tokens, layout shell, and typography in `DESIGN.md`, and migrate all API calls onto `packages/api-client`.
- **Done when:**
  - Web app layout shell, navigation, header, theme tokens match `DESIGN.md`.
  - Every existing web screen restyled to match its web design counterpart.
  - Web app migrated from ad-hoc fetch handlers to typed methods in `packages/api-client`.
  - Web test suite passes with full typecheck and lint clean.

### Session 3: Lights (Brightness / Colour / White) and Routines
Expand home control in core and both apps, and implement routines execution on Procrastinate.
- **Done when:**
  - Core: `home.light_set` supporting brightness, RGB colour, white colour temperature, and transition time via Home Assistant light intent.
  - `routines` tool server and Procrastinate scheduler with triggers and approval rules from App flows.
  - Light control sheets (sliders for brightness, colour wheels / white temp presets) in both mobile and web.
  - Routine management and trigger screens in both apps.
  - Unit and integration tests passing across core, web, and mobile.

### Session 4: Wardrobe Engine Integration
Integrate wardrobe recommendations and clothing tracking.
- **Done when:**
  - `wardrobe` tool server calling Wardrobe Engine API (with work-laptop fake).
  - Outfits included in the morning brief on office days and before events.
  - Wardrobe screens (outfits, items, logging) and chat cards in both apps.
  - Tests covering outfit generation, brief inclusion, and role privacy.

### Session 5: People Invites, Services, System Status, and Usage
Complete household management, homelab integration, system monitoring, and LLM usage metrics.
- **Done when:**
  - People invites via `Invitations` interface (fake at work, Authentik in M13).
  - Services scan and connect by encrypted key.
  - System status dashboard (Postgres, Valkey, LiteLLM, Home Assistant, etc.).
  - LLM Usage tracking and charts from LiteLLM proxy stats.
  - All screens functional in both mobile and web apps with full tests.

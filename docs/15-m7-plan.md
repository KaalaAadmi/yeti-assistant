# Milestone 7 plan: home control (branch `m7-home`)

## Goal and done when
"turn off the living room lights" works against the fake house and, with `home-assistant` live,
against the exposed devices only.

## Sources of truth
- PRD: role table (owner, partner, flatmate, guest device permissions) and "Who approves what"
- TRD: Home Assistant sections, Device control URL (`/api/mcp/assist`)
- Data model: `rooms` (with `ha_area_id`, `name`, `private_to`), `turns.room_id`
- Connectors and API: `home` tool server, `GET /v1/home/rooms`, `POST /v1/home/actions`
- `QUESTIONS.md`: Q18 (locks, alarms, garages with `policy.HOME_RULES`)

---

## 1. Architecture and components

```
[ Web App / Chat / Voice / Discord ]
                │
                ▼
      [ Policy & Permission Gate ]
       - Checks person role (owner, partner, flatmate, guest)
       - Checks room privacy (`rooms.private_to`)
       - Checks device domain & action (Q18 HOME_RULES for locks/alarms)
                │
                ▼
       [ Home Service & Tools ]
       - `list_rooms(user)`
       - `get_state(user, device_or_room)`
       - `lights_on(user, room_or_name, brightness?)`
       - `lights_off(user, room_or_name)`
       - `set_scene(user, scene_name)`
       - `switch_plug(user, plug_name, on)`
                │
                ▼
   [ Home Assistant Client (/api/mcp/assist) ]
   - Device control MCP endpoint only
   - Introspects entities via `GetLiveContext`
   - Executes intents (`HassTurnOn`, `HassTurnOff`, `HassLightSet`, etc.)
   - Confirms outcome from HA reply (never assumes done on hope)
```

---

## 2. Database migrations
New migration: `core/migrations/20250101000013_rooms.sql`
- `rooms` table:
  - `id uuid PRIMARY KEY`
  - `ha_area_id text UNIQUE NOT NULL`
  - `name text NOT NULL`
  - `private_to uuid REFERENCES users ON DELETE SET NULL`
- `turns.room_id uuid REFERENCES rooms ON DELETE SET NULL`
- Index on `rooms(ha_area_id)` and `rooms(private_to)`

---

## 3. Policy & Permissions (`yeti/policy.py`)
- **Roles:**
  - `owner` and `partner`: full control of shared rooms (all exposed devices, scenes, scripts, plugs; locks/alarms with approval).
  - `flatmate`: lights, plugs, and scenes in shared rooms only. Locks, alarms, garages, scripts with no area, and private rooms are refused.
  - `guest`: no tool access (refused).
- **Private rooms (`rooms.private_to`):**
  - If a room is private to User A, ONLY User A can read or control devices in that room.
  - Everyone else (including owner/partner) is refused (`policy.NOT_ALLOWED`).
- **Locks and alarms:**
  - Preserves Q18: `lock.unlock`, garage `open_cover`, `alarm_disarm` are `FORBIDDEN`.
  - `lock.lock`, garage `close_cover`, `alarm_arm_*` are `SENSITIVE` (creates approval for owner / `house_devices` grantee).
- **Not exposed:**
  - Entities not exposed to Assist in `GetLiveContext` do not exist to YETI ("I can't reach that device").

---

## 4. Fake House extensions (`yeti/connectors/fake_home.py`)
- Areas:
  - `living_room` ("Living Room"): `living room lights` (light), `movie night` (scene)
  - `kitchen` ("Kitchen"): `kitchen lights` (light), `coffee machine plug` (switch)
  - `hall` ("Hall"): `hall light` (light), `front door` (lock)
  - `arnav_bedroom` ("Arnav's Bedroom"): `bedroom lamp` (light), `fan plug` (switch)
  - `garage` ("Garage"): `garage lights` (light), `garage door` (cover)
  - Global: `house alarm` (alarm_control_panel), `morning announcement` (script)
- `GetLiveContext` returns formatted text including `names`, `domain`, `state`, and `area`.
- Simulated tool execution returns explicit confirmation text; fake returns `(demo data)`.

---

## 5. Home Assistant Client & Home Service (`yeti/connectors/home_assistant.py` & `yeti/home.py`)
- Sync areas & entities from `GetLiveContext` into `rooms` store.
- Wrap Assist intents (`HassTurnOn`, `HassTurnOff`, `HassLightSet`, etc.) into structured methods.
- Confirm state changes from HA response.

---

## 6. Core REST API (`yeti/main.py`)
- `GET /v1/home/rooms`: Lists rooms and their devices filtered by what the caller may see/control.
- `POST /v1/home/actions`: Runs device control action through the policy gate.
- `PATCH /v1/home/rooms/{room_id}`: Allows owner to set or clear `private_to` on a room.

---

## 7. Web App (`apps/web`)
- Add `Home` tab to navigation in `Shell.tsx`.
- Create `src/components/Home.tsx`:
  - Renders accessible rooms and their devices (lights, plugs, scenes, etc.) with current state.
  - Toggles for on/off with live feedback and periodic short poll (5s) for state refresh.
  - Room privacy badge / setting for owner.

---

## 8. Evals and Tests
- Eval cases in `evals/main-agent.yaml`:
  - "turn off the living room lights"
  - Flatmate trying Arnav's bedroom light (refused)
  - Scene activation ("set scene movie night")
  - Read device state ("is the hall light on?")
  - Unlock refused
  - Lock approval
  - Unexposed device refused ("I can't reach that")
  - Spoken voice limit (two sentences)
- Pytest suite:
  - Unit tests for room privacy, role permissions, fake house tools, API endpoints, error paths.
- Web tests:
  - Vitest component tests for `Home.tsx`.

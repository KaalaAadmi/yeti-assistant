# YETI design: web app and phone app

This is the design for YETI's web app and phone app. It is the written source of truth: when a
picture and this file disagree, this file wins, then the iOS reference sources, then the PNGs.

- Figma file "YETI – App & Web UI" (owner's account): tokens, components, every web screen.
  Pictures of it are in `docs/design/web/`.
- Design canvas "YETI – iOS app": every phone screen, with a working approval prototype.
  Pictures are in `docs/design/ios/`. The HTML/CSS source of each screen is in
  `docs/design/ios-source/`. Read the inline styles for exact sizes. The files need the canvas
  runtime to render, so don't try to open them in a browser.
- `docs/design/tokens.json`: every colour, size and timing below, in one file. Code reads it;
  nobody copies hex values by hand.

## 1. The idea

YETI is a calm, dark, warm assistant. It has one strong colour, a dark pink, and a living orb
that shows what it is doing. Everything else stays quiet.

- **One accent.** Dark pink is for the one thing to do next: the primary button, the active tab,
  the focused input, a link. If two pink things compete on one screen, one of them is wrong.
- **Colour means something.** Mint means done. Amber means waiting for a person. Orange-red
  means failed. Violet means private and appears nowhere else. Blue-grey is information. Every
  state colour comes with an icon and words, never colour alone.
- **Motion explains, never decorates.** Things move to show where they came from or what
  changed. Nothing loops except the orb while YETI is working.
- **No AI clichés:** no pink-to-purple gradients, no sparkles, no glassy cards, no emoji in the
  interface.

## 2. Colour

The colours were picked with colour theory, not by eye:

- The ground is a warm dark grey, tinted slightly towards the accent (hue about 300°). That
  makes the pink feel at home rather than stuck on.
- Mint is pink's complement on the colour wheel, so "done" is the clearest possible contrast to
  "act here".
- Amber and orange-red sit between them as the warm warnings. Violet is the one cool accent,
  kept for privacy.

All text pairs pass WCAG AA. They were measured, not guessed:

| Token | Hex | Use | Contrast |
|---|---|---|---|
| `bg/base` | #121014 | page ground | — |
| `bg/raised` | #18151B | sidebar, tab bar, status rows | — |
| `surface/card` | #1F1B23 | cards, bubbles, inputs | — |
| `surface/elevated` | #28232D | sheets, toasts, secondary buttons | — |
| `surface/hover` | #322B38 | hover and pressed rows, off switches | — |
| `border/subtle` | #2E2833 | card edges, dividers | — |
| `border/strong` | #463E4D | inputs, secondary buttons | — |
| `text/primary` | #F5EEF3 | body text | 16.6:1 on base |
| `text/secondary` | #BBB0BA | supporting text | 9.0:1 |
| `text/muted` | #8E8495 | captions, timestamps | 5.3:1 on base, 4.75:1 on card |
| `text/on-accent` | #FFF5F8 | text on pink | 5.5:1 on accent |
| `accent/primary` | #C2185B | primary buttons, active states | 3.2:1 on base (shapes only, never text) |
| `accent/hover` / `accent/pressed` | #D81B60 / #A0144B | button states | — |
| `accent/text` | #F27AA6 | pink text and links, active icons | 7.3:1 |
| `accent/subtle` | #3A1628 | user bubbles, active nav row, avatars | — |
| `accent/glow` | #FF4F8B | orb glow, streaming caret only | — |
| `orb/coral` | #FF8A65 | orb "using tools" only | — |
| `state/success` (+ `-subtle`) | #46D3AE / #123029 | done | 10.1:1 |
| `state/warning` (+ `-subtle`) | #F2BA52 / #33281A | waiting for a person, expiring | 10.7:1 |
| `state/danger` (+ `-subtle`) | #FF6F4E / #3A1D17 | failed, reject, remove | 6.9:1 |
| `state/info` | #93AACB | weather, neutral info | 8.0:1 |
| `state/private` (+ `-subtle`) | #B79CFF / #251E38 | private answers and private items only | 8.3:1 |

There is no light theme yet. Write the code so one could be added: components read tokens,
never hex values.

## 3. Type, space, shape

- **Fonts:**
  - Sora SemiBold or Bold for headings and big numbers.
  - Geist Regular, Medium or SemiBold for everything else.
  - Geist Mono for times, IDs, codes and countdowns.
  - All three are open source on Google Fonts. On the phone, load them with `expo-font`.
- **Scale, size/line height in px:**

| Style | Web | Phone |
|---|---|---|
| display | 40/48 | 34/40 |
| h1 | 28/36 | 26–28/32–34 |
| h2 | 20/28 | 19–21/26 |
| h3 | 16/22 | 16/22 |
| body | 15/22 | 16/23 |
| small | 13/18 | 13/18 |
| caption | 11/14, uppercase, +0.6 tracking | same |
| mono | 12–13/16–18 | same |

  On the phone the body is 16 px so iOS never zooms an input.
- **Spacing:** steps of 4: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64.
- **Radius:**
  - 10 for small controls;
  - 12–14 for buttons;
  - 16–18 for cards and bubbles;
  - 28 for sheets;
  - full for chips, avatars and switches.
  - Chat bubbles have one tighter corner (6) on the speaker's side.
- **Touch targets:** at least 44×44 on the phone. Buttons are 50 px tall on the phone and 38 px
  on the web.
- **Icons:** Lucide, stroke 1.75. Use 18 px in the web sidebar, 22–24 px in phone rows and tabs.
  On the web, use `lucide-react`. On the phone, use `lucide-react-native` (it needs
  `react-native-svg`, which is fine to add).

## 4. The orb

The orb is YETI's face. One orb appears per running request. It shows one of these states:

| State | Colours (highlight, body, edge) | Motion |
|---|---|---|
| idle | #5A3A4C, #3A1628, #28232D | slow breathe, 4 s |
| thinking | #FFB3CC, #FF4F8B, #C2185B | breathe 2.4 s: scale 1 → 1.06, brightness up 12% |
| using tools | #FFC2A6, #FF8A65, #C2185B | swirl, one turn per 1.6 s |
| writing | #FFD0B8, #FF8A65, #FF4F8B | breathe 2.4 s; the reply streams beside it with a pink caret |
| waiting for a person | #FFE2A6, #F2BA52, #A0144B | breathe 2.4 s; amber card border; countdown in mono |
| done | #C9FFF0, #46D3AE, #1F6B58 | one pop (scale 0.6 → 1, 320 ms, slight overshoot), then still |
| failed | #FFC4B5, #FF6F4E, #7A2416 | still; no motion on failure |
| private | #E4D8FF, #B79CFF, #4B3A80 | breathe; violet card |

- **How it is drawn:**
  - a radial gradient with the highlight at about 34%/30%;
  - a soft outer glow in the body colour, with opacity per state: idle 0.25, thinking 0.6, tools 0.65,
    writing 0.55, waiting 0.5, done 0.4, failed 0.45, private 0.45;
  - a small white highlight on top.
- The CSS in `ios-source/*.dc.html` (`.orb`, `.o-*`) is the reference.
- The TRD says `thinking-orbs` draws the orbs, inside a DOM component (`'use dom'`) on the phone.
  - Keep it if it can be given these colours and states.
  - If it can't, draw this orb yourself (CSS on the web, the same CSS inside the DOM component on
    the phone).
  - Say which you did.
- **Sizes:**
  - 12–14 px beside a sub-step or a history row;
  - 24–32 px on a status card;
  - 48–52 px in an approval sheet;
  - 72–96 px on empty, done and failed screens;
  - 22 px as the logo in the sidebar.

## 5. Motion

| Token | Value | Used for |
|---|---|---|
| quick | 120 ms, ease-out | hover, press, switch |
| standard | 220 ms, ease-out | fades, list changes, toasts |
| emphasis | 320 ms, cubic-bezier(.2,.8,.2,1) | sheets, page changes, the done pop |
| exit | 180 ms, ease-in | anything leaving |
| stream | spring, stiffness 420, damping 38 | new message bubbles, the status card growing |
| stagger | 30 ms per item, at most 8 items | suggestions, list first load |
| orb | 2.4 s breathe, 1.6 s swirl | section 4 |

- **Reduced motion** (`prefers-reduced-motion`, or iOS Reduce Motion):
  - every movement becomes a 200 ms fade;
  - orbs stand still;
  - skeletons don't shimmer.
- **Phone haptics:**
  - a light tick when a tool step finishes;
  - success after an approval;
  - warning after a reject or a failure;
  - nothing on ordinary taps.
- **Rules:**
  - animate only `transform` and `opacity`;
  - never block input during an animation;
  - never delay content to finish an animation;
  - the user can type while YETI works.

## 6. Components

These are drawn in Figma page 01 ("Components"). The names here match the Figma names, so the
code should use the same names:

- **Button:** Primary, Secondary, Ghost, Danger. Optional leading icon. Only one Primary per
  view.
- **IconButton:** Send (pink circle), Secondary. Every icon-only button has an accessible label.
- **Chip:** Demo, Private, Waiting, Done, Failed, Role, Sources. A chip is a status label, never
  a button.
- **Composer:**
  - a rounded input with attach, voice and send;
  - pink focus ring with a soft glow;
  - Enter sends on the web, Shift+Enter adds a new line;
  - while YETI works, Send stays usable and Esc (web) or the Stop button cancels.
- **Nav/Item:** Active, Badge, Default. On the phone, the tab bar works the same way: the active
  tab is pink, and badges are pink pills.
- **Message:** User (accent/subtle, right), Yeti (card, left), Private (violet border plus a
  Private chip).
- **StatusRow:**
  - an orb, a label, the tool names, a mono timer;
  - one row per sub-step under it, with a mint tick when done;
  - it grows in place, it is not a new message.
- **ApprovalCard:** Pending (amber border, Reject and Approve), Approved (mint), Rejected
  (orange-red).
  - A Discord link request adds the amber warning "Only approve if this is your own Discord
    account."
  - A request made after reading the web adds "YETI chose this after reading a web page."
- **Toast:**
  - bottom-right on the web, top on the phone, at most 3;
  - success toasts leave after 5 s;
  - toasts with buttons stay until handled.
- **Row/Device, Segmented, Switch, Skeleton:** as drawn.

## 7. Screens

### Web (1440 wide; must also work down to 390)

The shell:
- a 248 px sidebar on `bg/raised`;
- the logo orb;
- the main group: Chat, Today, Approvals (with a badge), Home, Lists, Reminders, Notes, Memory,
  Media;
- a "House" group for the owner only: People, Connectors, History, Proposals;
- Settings and the signed-in person at the bottom.
Below 900 px, the sidebar becomes a top bar with a menu sheet.

| Screen | What it must show |
|---|---|
| Sign in | the orb and "Sign in"; the dev picker under it only in a development build with dev login on; "Signed out. Sign in again." after a refused refresh |
| Export (someone removed) | "Take your things": one button, Download my data |
| Finish Google Calendar | "Connecting…", a refusal in core's words, or "Finish in the YETI app" when the phone started it |
| Sign in (dev picker) | the mascot, "Who's talking to YETI?", one row per person with their role; the chosen row gets a pink border |
| Chat, empty | the mascot, a greeting, suggestion chips, the focused composer |
| Chat, active | a conversation list (search, Today/Yesterday); the thread with bubbles, source chips, the status card and a streaming reply |
| Today | weather, commute ("Leave by" in big pink), the office week dots, the morning brief, calendar, the evening office/home question |
| Approvals | Waiting/Decided tabs, the approval cards, a "This browser" card (passkey state) |
| Home | rooms as cards, a switch per device, scenes with Run, the lock with an approval chip, private rooms with a violet chip |
| Lists | lists side by side, shared/personal chip, an add row, ticked items struck through and moved down |
| Reminders | Today/Repeating/Places groups, a timers card with progress |
| Notes | note list (personal, private with a lock icon, shared), the editor, a "YETI wants to add…" suggestion bar |
| Memory | All/Personal/Private tabs, one fact per row with its source and Forget; private rows are violet |
| Media | search, request tiles with state chips (available, downloading %, waiting for owner, not released) |
| People | table: person, role, devices, Discord, areas; blocked accounts with Unblock; the "Removing someone" explainer |
| Connectors | one card each: what it can touch, state (connected, degraded, off), one action |
| History | time, orb, what, who, through what, result; private requests show only "Private request" to others |
| Proposals | why, a mono diff, Dismiss/Accept |
| Settings | side menu; Personality (segmented), Mornings, Location sharing, Discord link |

**States and roles** (in Figma, page 02, rows 3–4):
- Partner Home;
- Flatmate Home;
- Guest Chat;
- Chat waiting for approval;
- Chat private answer;
- Chat failed and offline;
- Today loading (skeletons);
- toasts and notices;
- signed out (removed or expired);
- the role matrix (below).

### Phone (390×844, iOS first)

The tab bar: Chat, Today, Approvals (with a badge), Home, More. Lists, Reminders, Notes, Media
and Settings live under More. A guest sees no tab bar.

| Screen | Notes |
|---|---|
| Sign in | the orb and "Sign in"; then, with no way to approve yet, "Register with Face ID" or "Not now" |
| One more step | after registering a second device: approve it elsewhere, matching the code shown |
| Sign in (dev picker) | the orb, rows per person; the chosen row is pink |
| Chat, empty | a big idle orb, greeting, suggestions, the composer above the tab bar |
| Chat, working | back, title, surface chip; bubbles; the status card with sub-steps; the streaming caret |
| Approvals | cards; tapping one opens the sheet |
| Approve sheet | the waiting orb, question, expiry, a details list (device, action, "Signed by: This iPhone · Secure Enclave"), Reject and Approve. Both ask for Face ID; Reject is signed too. |
| Approved / Rejected | a big done or failed orb, one line on what happened and who was told |
| Today | Leave by, weather, brief, the office/home question |
| Home | rooms with switches; lock with "asks for approval" |
| Lists, More, Settings | as drawn |
| Register this iPhone | what the key is, Face ID, what happens if Face ID changes |
| Simulator | "Approvals need a real iPhone" with a failed orb, and nothing else blocked |
| Lock screen | content-free notices only: "Something needs your approval", "Reminder", "Your morning brief is ready" |
| Offline | a red bar "Can't reach YETI. Check your connection.", a failed request with Try again, queued messages. Household members don't need Tailscale |
| Owner without Tailscale | House screens (People, Connectors, Services, System, Usage, Proposals, Wardrobe), the space panel in Media and the buttons that change them show one line, "Turn on Tailscale to open this", instead of an error. History and the device list show "Only yours. Turn on Tailscale to see everyone's." above the list. Core says which it is (`GET /v1/me`, `via_tailscale`); the app asks again when it comes to the front. The web app does the same |
| Partner Approvals, Flatmate Home, Guest Chat | role variants |
| More | a hub, in grouped lists: Yours (Lists, Reminders, Notes, Memory, Media), House for the owner only (People, Connectors, History, Proposals), then Settings |
| Chats | the conversation list: search, Today/Yesterday, a live orb on a running chat, a lock on private chats. The Chat tab opens the latest chat; the list sits one step back. |
| Reminders | a running timer card with progress; Today, Repeating and Places groups |
| Notes, Note | the list (personal, private, shared house); the editor with a "YETI wants to add…" card, Add it or Dismiss |
| Memory | All/Personal/Private; Forget asks once in a sheet, then the row goes. This is a working prototype on the canvas. |
| Media | posters with state: Ready (Open in Jellyfin), Downloading with progress, Needs you (Approve/Reject, owner only), Not released yet |
| Settings | scrolls: you, personality (segmented), mornings, location, this iPhone, Discord, sign out |
| Discord | the linked account, Unlink, how linking works in 3 steps, "Discord can never approve" |
| People, Person | everyone with role and devices, blocked accounts; one person's role, what they can use, devices, Remove… with what removal does |
| Connectors, History, Proposals | phone versions of the web screens |
| Chat: waiting for the owner | Marco's view: amber status card with countdown and Cancel; the answer arrives as a mint line in the chat |
| Chat: private answer | a violet "Private" line, then a violet-bordered answer |
| Today: loading | skeletons in the real cards' shapes, shimmering |
| In-app notices | banners drop from the top; at most 3; buttons never approve |
| Turn on notices | asked before the iOS permission prompt, saying what notices are for and that the lock screen never shows content |
| Notice, expanded | after unlock: the words, then Done and "Remind me in 1 hour" |
| Signed out | removed or session ended; the guest version names when the pass ended; the key and cached chats are deleted |
| Add someone, Invite, Welcome | Arnav: name, role, what they can use, what they can approve, Create invite (Face ID). The invite is a one-use QR code and link that lasts 24 hours. The invitee's phone shows what is logged and kept, an optional voice toggle, then device registration. |
| Home (updated, scrolls) | the routines button in the header; Arnav's room first, with the bedroom light tile showing its colour; vacuum card (Clean whole home, Choose rooms, saved sets); hall lock; Tesla "Not connected yet" |
| Light | glow preview in the light's colour; power; brightness; Colour (8 swatches) or White (warm-to-cool slider); looks (Reading, Relax…); "Make a routine with this light". A working prototype on the canvas. |
| Chat: lights by words | a light card in the reply; a routine proposal card with Save (Face ID) and Edit |
| Routines, Routine editor | routines with when, what and an on/off switch; house routines marked approved. The editor has the trigger chips, the time, the days, the steps, "only if", a note on who approves, Run now and Save. |
| Vacuum: choose rooms | a sheet: rooms numbered in the order ticked, mode, passes, save as a set, a warning when someone is home |
| Today with outfit | on an office day with an evening event: the outfit card (four item photos, why, Wore this / Another option) under Leave by |
| Chat: outfit and buy-or-skip | an outfit for an event with item photos; a shop photo answered "Skip" with the reason |
| Wardrobe, Add an item | items grid (photo slots), filters, and when to suggest outfits; adding an item: the photo, the Engine's tags, save to the "Clothes" album |
| Services, Connect | found / connected / not through YETI; connecting: what YETI will do, where the key is, paste, Test and save (Face ID) |
| System | both boxes with meters, what needs a look (Restart…), internet, disks, backups, updates marked "maintenance" |
| Usage, Jobs | spend against the cap, share run in the house, by role, Raise this month (Face ID); jobs with steps, a browser job waiting with its screenshot, a finished job with preview and repo |
| Music, Voice and skills | now playing with the speaker picker; voice enrolment, quiet mode, skills on and off |

The More tab now lists Yours (Lists, Reminders, Notes, Memory, Wardrobe, Media, Music, Routines),
House for the owner (People, Services, System, Usage, Jobs, History, Proposals) and Settings. It
scrolls.

### Web screens added after the Figma limit

These are on the canvas's second page, "Web app · new screens":
- People with the Add someone panel and its invite;
- Lights and routines;
- Wardrobe;
- Services and System;
- Usage and Jobs.

They use the same sidebar as the Figma web screens, plus Routines, Wardrobe, Music, Services,
System, Usage and Jobs. Where a web screen isn't drawn, it is the phone screen laid out in the web
shell: a sidebar, a 1120 px content column, and cards in a grid.

The "Approvals" artboard on the canvas is a working prototype of the flow: list, sheet, Face ID,
done or rejected.

## 8. Who sees what

Each screen is drawn once, as the owner. A role variant is drawn only where the screen differs.

| Screen | Owner | Partner | Flatmate | Guest |
|---|---|---|---|---|
| Chat | ✓ | ✓ | ✓ | ✓ no tools |
| Today | ✓ | ✓ | ✓ | — |
| Approvals | decides all | own links and own requests | own links and own requests | — |
| Home | all rooms | shared rooms and rooms shared with her | shared rooms only; lock asks the owner | — |
| Lists, Reminders, Notes | ✓ | ✓ | ✓ | — |
| Memory | own only | own only | own only | nothing kept |
| Media | request and approve | request | request; owner approves | — |
| People, Connectors, Services, System, Usage, Jobs, Proposals, Wardrobe | ✓ | — | — | — |
| History | everyone's | own | own | — |
| Lights | all, including his room | shared rooms and rooms shared with her | shared rooms only | — |
| Routines | own, and approves house routines | own; house ones if granted | own rooms only; house ones go to the owner | — |
| Settings | all | own profile, devices, Discord | own profile, devices, Discord | — |
| Private answers | own | own | own | — |

- Hidden means not drawn at all. Never grey out something a person can't use, and never hint
  that a private room exists.
- The server decides what each person gets. The interface only reflects it.

### Where the spec overrides the pictures

The pictures are not redrawn. Where they disagree with the PRD, build what the PRD says.

- **Media needs no approval**, so there is no flatmate caption, and the role matrix's "request +
  approve" and "request; owner approves" do not apply.
- **A removed person's private notes and memory are deleted after 7 days**, not the 30 on the People
  picture.
- **Settings** has the PRD's two styles, Composed and Tired, not three tones.
- **Home** has no polling note.

## 9. Words

- Short and plain.
- Say what happened and what the person can do: "That didn't work. Nothing was changed.
  [Try again]".
- Give times in 24-hour form in Geist Mono.
- Name people by first name.
- Never blame the person.
- Never show a stack trace.

## 10. Done means

Before a screen counts as built:
- It uses only tokens.
- It matches its picture at the same width.
- Text contrast passes.
- It works with reduced motion.
- Every control works with a keyboard (web) or VoiceOver (phone).
- Touch targets are at least 44 px.
- It has empty, loading and error states.
- The role table holds.

## 11. Spec coverage

Every feature in the spec's PRD feature table, cross-checked on 14 Dec 2026, mapped to where it
appears.
- Phone screens are on the Design canvas, first page.
- "Web" means the Figma file, or the canvas's second page.
- Features answered in Chat use the same answer cards on the phone and the web.

| Area | Feature (priority) | Where it is designed |
|---|---|---|
| Talking | Text chat in the apps (P0) | Chat empty, working, offline; web Chat |
| Talking | Discord bot (P0) | Discord's own interface; the link flow is in Settings → Discord and Approvals |
| Talking | Live request status, an orb per request and per sub-agent (P0) | Chat working; Chat parallel sub-agents |
| Talking | Voice in the app: hold to talk, spoken reply (P1) | Chat hold to talk |
| Talking | Conversation list (P2) | Chats |
| Talking | Voice ID, consent first (P1) | Voice and skills; Your voice; Welcome (optional toggle) |
| Talking | Wake word and room voice (P1) | Hardware. The app side is quiet mode and "speak replies in your room" in Voice and skills |
| Talking | Android app (P1) | The same screens; approvals use Android's biometric prompt instead of Face ID |
| Talking | Laptop app and laptop assistant (P2) | Not designed. It is a third app, after the phone and the web |
| Core | Permissions, approvals on the owner's device (P0) | Approvals with the Face ID flow; Partner Approvals; Chat waiting for the owner; web Approvals |
| Core | People: add, remove, roles, approval grants (P0) | People, Person, Add someone, Invite, Welcome; web People with the invite panel |
| Core | Command log and per-person suggestions (P0) | History; Proposals |
| Core | Memory in the vault with proposals (P0) | Proposals: Approve, Edit, Reject |
| Core | Notes for everyone (P0) | Notes, Note |
| Core | Memory for everyone (P1) | Memory, with Forget |
| Core | Parallel sub-agents, local first (P1) | Chat parallel sub-agents |
| Core | Budget controls (P1) | Usage; web Usage and Jobs |
| Core | Skills YETI writes itself (P1) | Proposals (skill with dry run); skills on and off in Voice and skills |
| Core | Services screen (P1) | Services, Connect; web Services and System |
| Core | Personality: Composed or Tired, per person | Settings → Personality. The Figma web Settings shows three tones; this table and the phone screen win |
| Home | Lights, plugs, scenes; brightness, colour, white (P0) | Home, Light, Chat lights by words; web Lights and routines |
| Home | Routines (P0) | Routines, Routine editor, the routine card in Chat |
| Home | Vacuum: whole home, rooms, saved sets, widget (P1) | Home vacuum card, Choose rooms, Vacuum running, Widgets and Siri shortcuts |
| Home | Tesla (P1) | Home "Not connected yet"; Tesla once connected |
| Mornings | Morning brief (P0) | Today; the brief notice on the lock screen |
| Mornings | Wake detection, re-wake (P1) | Notices; Running late |
| Office days | Night-before check-in (P0) | Today "Office or home tomorrow?"; notice buttons |
| Office days | Live Luas and bus, leave-by, late replanning (P0) | Today; Running late. The leave-by widget is waived until after Gate 0 |
| Office days | Office-day tracking, days off (P0) | Today office week with "Mark a day off"; web Today |
| Daily life | Shopping lists, reminder near the shop (P0) | Lists; Reminders → Places |
| Daily life | Reminders and timers (P0) | Reminders; in-app notices; expanded notice with Done and snooze |
| Daily life | Bills and spending from Firefly (P1) | Chat money (private) |
| Daily life | Birthdays and important dates (P1) | Today → Coming up |
| Daily life | Gym and HYROX plan from Fitbit (P1) | Chat training (private) |
| Daily life | Wardrobe (P1) | Today with outfit, Chat outfit and buy-or-skip, Wardrobe, Add an item; web Wardrobe |
| Daily life | Documents in Paperless (P1) | Chat documents: file a letter, find a warranty |
| Daily life | Recipes and meals in Mealie (P1) | Chat meals |
| Daily life | Habits in Neohabit, gym log in openGym (P1) | Chat training |
| Daily life | Documents saved to Nextcloud (P1) | Chat documents |
| Media | Requests through Sherpa, who requested what (P0) | Media; web Media |
| Media | Low space, delete-first list (P0) | Media → Running low on space |
| Media | Music player (P1) | Music |
| Media | Suggestions from Jellyfin and Trakt (P1) | Media → Suggested for you |
| Media | Download status (P1) | Media (Downloading %) |
| Media | Kavita and Audiobookshelf (P1) | Media → Reading and listening |
| Homelab | Status, alerts, restarts, backups (P1) | System; Chat homelab; web Services and System |
| Homelab | "Is everything up?", internet, disks (P1) | Chat homelab; System |
| Homelab | n8n workflows (P1) | Chat homelab (an untagged one goes to Approvals) |
| Coding | Idea to sandboxed build, preview (P1) | Jobs: steps, live log, hand over to Claude Code, preview, repo |
| Coding | Kan tickets per job (P1) | Jobs → Kan board link; Chat homelab |
| Web | Web research (P0) | Chat with source chips |
| Web | YETI's browser with live view (P1) | Jobs browser job; Approvals |
| Content | ShotListed on Immich (P1) | ShotListed's own app |
| Content | Image and video generation (P2) | Jobs image job |

Rules that touch every screen are designed too:
- private replies in the app, never aloud or on Discord (Chat private answer);
- quiet mode (Voice and skills);
- consent and terms (Welcome);
- content-free notices (Lock screen);
- guests (Guest chat);
- removed people (Signed out).

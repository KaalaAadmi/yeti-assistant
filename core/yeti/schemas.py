"""Response shapes for the JSON routes. They exist so the web app's TypeScript types are generated
from core's OpenAPI instead of written by hand. The chat stream is not here: OpenAPI cannot describe
server-sent events, so `apps/web/src/api/stream.ts` documents `text`, `done` and `error`."""

import hashlib
import json
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field


class DevUser(BaseModel):
    id: UUID
    display_name: str
    role: str


class ConversationSummary(BaseModel):
    id: UUID
    channel: str
    last_at: datetime
    first_message: str | None


class Source(BaseModel):
    title: str
    url: str  # http or https only


class TurnRecord(BaseModel):
    id: UUID
    input_text: str
    reply_text: str | None
    status: str
    data_class: str | None
    used_fake_data: bool
    created_at: datetime
    channel: str = "web"  # "voice": the words were spoken, so the app marks them with a mic
    masked: bool = False  # another person's private request: its words are withheld
    sources: list[Source] = []


class ConnectorState(BaseModel):
    name: str
    state: str
    host: str | None


class Ticket(BaseModel):
    ticket: str


class AgentOut(BaseModel):
    run_id: UUID
    parent_run_id: UUID | None
    task: str
    role: str
    model: str | None
    data_class: str
    status: str


class RequestOut(BaseModel):
    turn_id: UUID
    conversation_id: UUID
    channel: str
    status: str
    outcome: str | None
    agents: list[AgentOut]


class Reloaded(BaseModel):
    source: str
    items: list[str]


class ToolCallRecord(BaseModel):
    server: str
    tool: str
    risk: str
    result: str
    output_summary: str | None
    duration_ms: int | None
    approval_id: UUID | None
    approval_status: str | None
    created_at: datetime


class HistoryEntry(BaseModel):
    id: UUID
    user_id: UUID | None
    user_name: str | None
    channel: str
    input_text: str
    reply_text: str | None
    status: str
    data_class: str | None
    used_fake_data: bool
    created_at: datetime
    masked: bool = False  # another person's private request: its words are withheld
    tool_calls: list[ToolCallRecord]


Area = Literal["shared_calendar", "shared_lists", "shared_notes", "house_routines", "house_devices"]


class ApprovalOut(BaseModel):
    id: UUID
    summary: str
    category: str
    area: str | None
    status: str
    expires_at: datetime
    requested_by: UUID | None
    approver_id: UUID | None
    action: dict | None = None  # exactly {server, tool, input}
    outcome: str | None = None  # ran | failed | interrupted, once an approved action has finished
    result: str | None = None  # what the action answered, in words
    decided_device: UUID | None = None  # which phone key signed the decision, if a phone did


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    # {"kind": "passkey", "credential": {...}} from the web,
    # {"kind": "device_key", "device_id", "nonce", "signature"} from a phone
    proof: dict


class DecisionOut(BaseModel):
    approval: ApprovalOut
    ran: bool  # true only on the one call that ran the action


class AuthConfig(BaseModel):
    dev_login: bool
    issuer: str | None
    client_id: str | None


class PasskeyRow(BaseModel):
    id: UUID
    status: Literal["active", "pending"]
    created_at: datetime


class PasskeyCount(BaseModel):
    count: int  # the ones that can approve
    items: list[PasskeyRow] | None = None  # on the list only
    pending: bool | None = None  # true: the one just added waits for an approval
    code: str | None = None  # and the code its approval card ends with


class PhoneKeyIn(BaseModel):
    platform: Literal["ios", "android"]
    public_key: Annotated[str, Field(min_length=40, max_length=400)]  # base64url, P-256


class PhoneOut(BaseModel):
    id: UUID
    person: str
    platform: Literal["ios", "android"]
    status: Literal["pending", "active", "removed"] = "active"
    last_seen: datetime | None = None
    created_at: datetime | None = None
    yours: bool


class PushTokenIn(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=256)]


class NoticeSettingOut(BaseModel):
    kind: str
    channel: Literal["phone", "discord", "both"]


class NoticeSettingsPatch(BaseModel):
    settings: list[NoticeSettingOut]


class NoticeOut(BaseModel):
    id: UUID
    kind: str
    summary: str | None = None
    action_data: dict | None = None
    status: str
    created_at: datetime


class NoticeActionOut(BaseModel):
    ok: bool
    action: str | None = None
    notice_id: UUID | None = None
    already_acted: bool = False


class DeviceChallenge(BaseModel):
    device_id: UUID
    nonce: str
    message: str  # exactly what the phone signs
    expires_in: int


class MeOut(BaseModel):
    id: UUID
    display_name: str
    role: str
    personality: Literal["composed", "tired"]
    address: str | None  # null: YETI uses their first name
    discord_linked: bool  # false for Arnav too: his account is set in the config, not linked
    discord_name: str | None = None  # the name the linked account asked with; null for Arnav
    via_tailscale: bool  # this request came over Tailscale: false, and Arnav's screens are shut


class MeSettings(BaseModel):
    personality: Literal["composed", "tired"]
    # This goes into a system prompt, so it is a short plain name or title and nothing else.
    address: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, max_length=30, pattern=r"^([A-Za-z][A-Za-z .'-]*)?$"
            ),
        ]
        | None
    ) = None


class ExportNote(BaseModel):
    title: str | None
    body: str
    scope: str
    created_at: datetime
    updated_at: datetime


class ExportMemory(BaseModel):
    text: str
    source: str | None
    source_at: str | None


class ExportOut(BaseModel):
    notes: list[ExportNote]
    memories: list[ExportMemory]


class PersonOut(BaseModel):
    id: UUID
    display_name: str
    role: str
    email: str | None
    discord_linked: bool
    discord_name: str | None = None  # the name the linked account asked with; null for Arnav
    grants: list[str]

    @computed_field
    @property
    def version(self) -> str:
        """What a change to this person is made from: it moves when anything a change sets does."""
        held = json.dumps([self.role, sorted(self.grants), self.email])
        return hashlib.sha256(held.encode()).hexdigest()[:16]


class PersonIn(BaseModel):
    display_name: Annotated[str, Field(min_length=1, max_length=80)]
    role: Literal["partner", "flatmate", "guest"]
    email: str | None = None
    grants: list[Area] = []


class PersonPatch(BaseModel):
    role: Literal["partner", "flatmate", "guest"] | None = None
    email: str | None = None
    grants: list[Area] | None = None
    version: str | None = None  # `PersonOut.version`: required to change a role or grants


class ShareIn(BaseModel):
    viewer_id: UUID


class ShareOut(BaseModel):
    viewer_id: UUID
    viewer_name: str
    created_at: datetime


class Candidate(BaseModel):
    id: UUID
    display_name: str


class Shares(BaseModel):
    shared_with: list[ShareOut]
    could_share_with: list[Candidate]  # everyone but you and the guests


class ZoneChange(BaseModel):
    zone: str
    event: Literal["arrive", "leave"]
    at: datetime


class SharedLocation(BaseModel):
    person_id: UUID
    person: str
    zone: str  # a zone, "away", or "unknown"
    since: datetime | None
    changes: list[ZoneChange]  # today's arrivals and departures since the grant


class NoteOut(BaseModel):
    id: UUID
    scope: Literal["personal", "shared"]
    title: str | None
    body: str
    mine: bool  # only the author edits, a shared note included
    can_delete: bool  # the author, Arnav, or a `shared_notes` grantee
    created_at: datetime
    updated_at: datetime


class NoteIn(BaseModel):
    body: Annotated[str, StringConstraints(min_length=1, max_length=20000)]
    title: Annotated[str, StringConstraints(max_length=200)] | None = None
    scope: Literal["personal", "shared"] = "personal"


class NotePatch(BaseModel):
    body: Annotated[str, StringConstraints(min_length=1, max_length=20000)] | None = None
    title: Annotated[str, StringConstraints(max_length=200)] | None = None
    scope: Literal["personal", "shared"] | None = None
    deleted: bool = False


class MemoryOut(BaseModel):
    id: str
    text: str
    data_class: Literal["personal", "private"]
    source: str | None = None  # the conversation it came from; null for an older fact
    source_at: date | None = None


class MemoryPatch(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class ProposalOut(BaseModel):
    id: UUID
    kind: str
    target_path: str
    diff: str
    reason: str
    status: Literal["open", "approved", "rejected"]
    created_at: datetime
    decided_at: datetime | None


class ProposalDecision(BaseModel):
    decision: Literal["approve", "reject"]


class ReminderIn(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=500)]
    when: datetime | None = None  # a time with no zone means Dublin time
    repeat: str | None = None  # an RRULE body, such as FREQ=WEEKLY;BYDAY=SU
    place: str | None = None
    event: Literal["arrive", "leave"] | None = None
    person: str | None = None  # another person's name, or "house"


class ReminderOut(BaseModel):
    id: UUID
    text: str
    status: str
    due_at: datetime | None
    repeats: bool
    place: str | None
    event: str | None
    for_house: bool
    mine: bool  # it is for you; false for a house reminder
    created_by_you: bool
    delivered_at: datetime | None


class ReminderAct(BaseModel):
    action: Literal["snooze", "done", "accept", "decline"]
    minutes: Annotated[int, Field(ge=1, le=24 * 60)] | None = None


class TimerIn(BaseModel):
    minutes: Annotated[float, Field(gt=0, le=24 * 60)]
    label: Annotated[str, Field(max_length=60)] = "Timer"


class TimerOut(BaseModel):
    id: UUID
    label: str
    due_at: datetime
    seconds: int  # the whole duration it was set for; 0 for a timer set before core kept it


class ItemOut(BaseModel):
    id: UUID
    text: str
    done: bool


class ListOut(BaseModel):
    id: UUID
    name: str
    shared: bool
    items: list[ItemOut]
    place: str | None = None  # where this person is reminded of it


class ItemIn(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=200)]


class ItemPatch(BaseModel):
    done: bool


class ZoneIn(BaseModel):
    person: Annotated[str, Field(min_length=1, max_length=80)]
    zone: Annotated[str, Field(min_length=1, max_length=60)]
    event: Annotated[str, Field(min_length=1, max_length=20)]
    at: datetime | None = None


class PhoneSignal(BaseModel):
    """What the Companion app reports. No field for a Wi-Fi name: `extra=forbid` refuses one."""

    model_config = ConfigDict(extra="forbid")

    person: Annotated[str, Field(min_length=1, max_length=80)]
    signal: Literal["charging_on", "charging_off", "focus_on", "focus_off"]
    wifi_home: bool | None = None  # on the home Wi-Fi, yes or no
    at: datetime | None = None


class ZoneOut(BaseModel):
    recorded: bool  # false: the same change was already there
    fired: int


class RemovedPerson(BaseModel):
    id: UUID
    display_name: str
    role: str
    removed_at: datetime
    deletes_at: datetime


class DevZoneIn(BaseModel):
    zone: Annotated[str, Field(min_length=1, max_length=60)]
    event: Annotated[str, Field(min_length=1, max_length=20)]


class DeviceOut(BaseModel):
    name: str
    domain: str
    state: str
    area: str
    brightness: int | None = None  # percent, only while a light is on


class RoomOut(BaseModel):
    id: str  # a room's id, or "global" for devices Home Assistant has in no area
    ha_area_id: str
    name: str
    private_to: UUID | None
    access: list[UUID]
    devices: list[DeviceOut]


class Health(BaseModel):
    status: str


class WebAuthnOptions(BaseModel):
    """The browser's own request shape, passed through whole: `extra` keeps every field."""

    model_config = ConfigDict(extra="allow")
    challenge: str


class PersonName(BaseModel):
    id: UUID
    display_name: str
    role: str


class RoomRef(BaseModel):
    id: UUID
    ha_area_id: str
    name: str
    private_to: UUID | None
    access: list[UUID]


class HomeActionOut(BaseModel):
    text: str
    fake: bool
    waiting_approval: bool
    approval_id: UUID | None = None


class Added(BaseModel):
    added: bool


class Ticked(BaseModel):
    done: bool


class Deleted(BaseModel):
    deleted: bool
    waiting_approval: bool
    approval_id: UUID | None = None


class Forgotten(BaseModel):
    forgotten: bool


class Done(BaseModel):
    ok: bool


class NoticeSent(BaseModel):
    status: str
    notice_id: UUID


class PhoneSeen(BaseModel):
    state: str | None


# Sherpa's rows (`docs/sherpa-api.md`). Another service sends them, so little is required.
class MediaResult(BaseModel):
    kind: str
    ref: str
    title: str
    year: int | None = None
    subtitle: str | None = None
    overview: str | None = None
    image: str | None = None
    in_library: bool = False
    display: str | None = None


class MediaRow(BaseModel):
    id: int
    kind: str
    title: str
    year: int | None = None
    status: str
    requested_by: int | str | None = None  # a Discord id, or null
    requested_by_name: str | None = None
    yeti_user_id: str | None = None
    size_bytes: int | None = None
    requested_at: str | None = None
    available_at: str | None = None
    is_owner: bool | None = None


class Download(BaseModel):
    app: str | None = None
    title: str
    progress: float = 0
    eta: str | None = None
    state: str | None = None


class SpacePerson(BaseModel):
    requested_by: int | str | None = None
    requested_by_name: str | None = None
    items: int = 0
    bytes: int = 0


class MediaSearch(BaseModel):
    results: list[MediaResult]


class MediaRequested(BaseModel):
    request: MediaRow
    fake: bool


class MediaRequests(BaseModel):
    requests: list[MediaRow]
    fake: bool


class MediaDownloads(BaseModel):
    downloads: list[Download]
    fake: bool


class MediaSpace(BaseModel):
    total_bytes: int
    used_bytes: int
    free_bytes: int
    people: list[SpacePerson] = []
    delete_first: list[MediaRow] = []
    fake: bool


class Acked(BaseModel):
    sent: bool


class Failed(BaseModel):
    failed: bool

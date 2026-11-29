"""Response shapes for the JSON routes. They exist so the web app's TypeScript types are generated
from core's OpenAPI instead of written by hand. The chat stream is not here: OpenAPI cannot describe
server-sent events, so `apps/web/src/api/stream.ts` documents `text`, `done` and `error`."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DevUser(BaseModel):
    id: UUID
    display_name: str
    role: str


class ConversationSummary(BaseModel):
    id: UUID
    channel: str
    last_at: datetime
    first_message: str | None


class TurnRecord(BaseModel):
    id: UUID
    input_text: str
    reply_text: str | None
    status: str
    data_class: str | None
    used_fake_data: bool
    created_at: datetime


class ConnectorState(BaseModel):
    name: str
    state: str
    host: str | None


class Reloaded(BaseModel):
    source: str
    items: list[str]

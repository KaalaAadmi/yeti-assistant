"""What the chat stream's events carry. OpenAPI cannot describe server-sent events, so this model
only documents their payloads, and the apps' types are generated from it."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from yeti.home_routines import RoutineDef
from yeti.schemas import Source
from yeti.wardrobe import BuyCheck, OutfitSet


class ChatDone(BaseModel):
    turn_id: UUID
    conversation_id: UUID
    data_class: Literal["public", "personal", "private"]
    demo: bool
    status: Literal["ok", "refused", "awaiting_approval", "error"]
    cut_off: bool  # the reply stopped at the model's output limit
    spoken: str | None  # voice only: what may be said aloud
    sources: list[Source]


class RoutineCard(BaseModel):
    kind: Literal["routine"]
    approval_id: UUID
    routine_id: UUID
    mine: bool  # this person's own device signs it
    approver: str
    summary: str
    definition: RoutineDef
    expires_at: str


class OutfitCard(OutfitSet):
    kind: Literal["outfit"]


class VerdictCard(BuyCheck):
    kind: Literal["verdict"]


class ChatStream(BaseModel):
    """`event: done` and `event: card`."""

    done: ChatDone
    card: RoutineCard | OutfitCard | VerdictCard

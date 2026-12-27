"""Run an approved action exactly as stored. Only the approval service calls this, after the gate's
own policy check. The home and email connectors are told the action is approved."""

from datetime import date
from uuid import UUID

from fastapi import FastAPI

from yeti.connectors import factory
from yeti.connectors.base import ConnectorError, Refused, ToolResult, TurnContext
from yeti.daily import set_reminder
from yeti.invites_api import (
    cancel_invite,
    change_person,
    create_invite,
    remove_person,
    restore_person,
)
from yeti.office_tools import day_of, plan_day
from yeti.policy import NOT_ALLOWED, REPLAYABLE_TOOLS

REMINDER_ARGS = ("when", "repeat", "place", "event", "person", "list")


async def replay_own(app: FastAPI, tool: str, given: dict) -> ToolResult:
    """The three writes a person asks for in their own words. A web page may have steered the
    model into asking, which is why they wait for an approval. Replayed as the asker, from the
    stored input alone."""
    asker = await app.state.users.by_id(UUID(given["user_id"]))
    if asker is None:
        return ToolResult("No such user.", False)
    match tool:
        case "AddItem":
            return await app.state.lists.add_item(
                asker, given["text"], given.get("list"), bool(given.get("personal"))
            )
        case "SetReminder":
            args = {k: given.get(k) for k in REMINDER_ARGS}
            return await set_reminder(app.state.daily, asker, given["text"], args, quiet=False)
        case _:
            today = date.fromisoformat(given["today"])  # "tomorrow" means the day it was asked
            return await plan_day(
                app.state.office,
                asker,
                day_of(given["when"], today),
                given["kind"],
                given.get("person"),
            )


async def build_email(app: FastAPI, email_store):
    require = await app.state.access.setting("email.require_approval", True)
    return factory.email(
        app.state.registry,
        app.state.credentials,
        app.state.settings,
        email_store,
        require_approval=bool(require),
    )


def make_executor(app: FastAPI, email_store):
    async def execute(action: dict, approval_id, turn_id) -> ToolResult:
        server, tool, given = action["server"], action["tool"], action["input"]
        match server:
            case "home-assistant":
                home = factory.home_assistant(
                    app.state.registry,
                    app.state.credentials,
                    app.state.settings.fake_tool_delay_ms,
                    room_store=getattr(app.state, "rooms", None),
                    house=getattr(app.state, "fake_house", None),
                )
                if home is None:
                    raise ConnectorError("Home Assistant isn't connected.")
                return await home.call(tool, given, approved=True)
            case "email":
                email = await build_email(app, email_store)
                if email is None:
                    raise ConnectorError("Email isn't connected.")
                return await email.send(
                    TurnContext(turn_id, touched_private=False),
                    given["person"],
                    given["subject"],
                    given["body"],
                    approval_id=approval_id,
                )
            case "location" if tool == "ShareLocation":
                return await app.state.location.grant_approved(
                    UUID(given["owner_id"]), UUID(given["viewer_id"])
                )
            case _ if (server, tool) in REPLAYABLE_TOOLS:
                return await replay_own(app, tool, given)
            case "people" if tool == "create_invite":
                return await create_invite(app, given)
            case "people" if tool == "cancel_invite":
                return await cancel_invite(app, given)
            case "people" if tool == "change_person":
                return await change_person(app, given)
            case "people" if tool == "remove_person":
                return await remove_person(app, given)
            case "people" if tool == "restore_person":
                return await restore_person(app, given)
            case "routines" if tool == "save_routine":
                return await app.state.home_routines.save_approved(given)
            case "lists":
                return await app.state.lists.approved(tool, given)
            case "notes" if tool == "DeleteNote":
                return await app.state.notes.delete_approved(
                    UUID(given["user_id"]), UUID(given["note_id"])
                )
            case "memory" if tool == "ForgetMemory":
                requester = await app.state.users.by_id(UUID(given["user_id"]))
                if requester and app.state.memory:
                    return await app.state.memory.forget_approved(requester, given["document_id"])
                return ToolResult("No such user or memory.", False)
            case "devices" if tool in ("AddDevice", "add_device"):
                if not await app.state.device_keys.activate(
                    UUID(given["device_id"]), UUID(given["user_id"])
                ):
                    raise Refused("That device is no longer waiting. Add it again.")
                return ToolResult("Approved: it can now approve for you.", False)
            case _:
                raise Refused(NOT_ALLOWED)

    return execute

"""Run an approved action exactly as stored. Only the approval service calls this, after the gate's
own policy check. The home and email connectors are told the action is approved."""

from uuid import UUID

from fastapi import FastAPI

from yeti.connectors import factory
from yeti.connectors.base import ConnectorError, Refused, ToolResult, TurnContext
from yeti.policy import NOT_ALLOWED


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
            case _:
                raise Refused(NOT_ALLOWED)

    return execute

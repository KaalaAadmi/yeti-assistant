"""The owner's reach into other people's things: their history, conversations and devices, any
room's access list, and what else is someone else's. It works from Tailscale only (Q100).

Everything that gives that reach asks here. Through the tunnel, over Discord and in the worker the
owner gets what any member gets. A test holds every other check of the owner's role to a list."""

from contextvars import ContextVar

# Set for each request by the network rules. Unset means no.
from_tailnet: ContextVar[bool] = ContextVar("from_tailnet", default=False)


def reaches_others(user) -> bool:
    return user.role == "owner" and from_tailnet.get()


class DevelopmentReach:
    """Development has no network rules, so every request counts as Tailscale."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        from_tailnet.set(True)
        await self.app(scope, receive, send)

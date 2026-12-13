"""Linking a Discord account to a person, approved on that person's own device.

A flatmate types `/link` in the server and picks a name. That makes a request for the person they
picked, who sees "Link Discord account <name> to you?" in the web app and approves it with a
passkey, as with any approval. Picking someone else's name does nothing until that person approves.

Rules, in the order they are checked when a request is made:

1. An account that is already linked (or is Arnav's) makes no request.
2. An account whose last three requests were all declined is blocked. Only Arnav clears it.
3. One request waits per Discord account (a unique index, so a race cannot make two).
4. The person must be an active partner or flatmate. Guests, removed people and Arnav are not.

A request runs out after an hour. The Discord account hears the outcome by DM, never in a channel.
Discord can't decide a request: the decision routes take a signed-in person and a device signature.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from yeti.approvals import ApprovalError, BadProof, Verifier
from yeti.auth import User

EXPIRES = timedelta(hours=1)
BLOCK_AT = 3  # declined requests, for one Discord account, before it is blocked
LINKABLE = ("partner", "flatmate")

ALREADY = "That account is already linked."
BLOCKED = "That account can't ask to link again. Ask Arnav to allow it."
PENDING = "A link request for that account is already waiting. It runs out after an hour."
NO_SUCH_PERSON = "I can't find that person."
NOT_LINKED = "That account isn't linked."
OWNER_ACCOUNT = "Arnav's account is set in YETI's settings. It can't be linked or unlinked here."

DM_LINKED = "You're linked. I'll answer you as {name} from now on."
DM_DECLINED = "That link request was declined."
DM_BLOCKED = "That link request was declined. This account can't ask again until Arnav allows it."
DM_EXPIRED = "That link request ran out. Send /link again if you still want it."


@dataclass(frozen=True)
class LinkRequest:
    id: UUID
    discord_id: str
    discord_name: str
    user_id: UUID
    status: str  # pending | approved | rejected | expired
    created_at: datetime
    decided_at: datetime | None = None

    @property
    def expires_at(self) -> datetime:
        return self.created_at + EXPIRES


class LinkStore(Protocol):
    async def add(self, request: LinkRequest) -> bool: ...  # False: one is already waiting
    async def get(self, request_id: UUID) -> LinkRequest | None: ...
    async def waiting_for(self, user_id: UUID, since: datetime) -> list[LinkRequest]: ...
    async def settle(
        self, request_id: UUID, status: str, since: datetime, now: datetime
    ) -> LinkRequest | None: ...
    async def lapse(self, since: datetime, now: datetime) -> list[LinkRequest]: ...
    async def rejections(self, discord_id: str) -> int: ...
    async def blocked(self, at_least: int) -> list[dict]: ...
    async def clear(self, discord_id: str) -> int: ...


class DiscordLinks:
    def __init__(
        self,
        store: LinkStore,
        users,
        outbox,
        live,
        clock: Callable[[], datetime],
        verifiers: dict[str, Verifier],
        owner_discord_id: Callable[[], str | None] = lambda: None,
    ):
        self.store, self.users, self.outbox, self.live = store, users, outbox, live
        self.clock, self.verifiers, self._owner_id = clock, verifiers, owner_discord_id

    def _since(self) -> datetime:
        return self.clock() - EXPIRES

    async def ask(self, discord_id: str, name: str, person_id: UUID) -> LinkRequest:
        """A request for `person_id`, made by the Discord account `discord_id`. Raises
        `ApprovalError(409, words)` with the plain reason when it can't be made."""
        await self.expire()  # a lapsed request must not hold the one place for this account
        if discord_id == self._owner_id() or await self.users.by_discord_id(discord_id):
            raise ApprovalError(409, ALREADY)
        if await self.store.rejections(discord_id) >= BLOCK_AT:
            raise ApprovalError(409, BLOCKED)
        person = await self.users.by_id(person_id)
        if person is None or person.role not in LINKABLE:
            raise ApprovalError(409, NO_SUCH_PERSON)
        request = LinkRequest(uuid4(), discord_id, name, person.id, "pending", self.clock())
        if not await self.store.add(request):
            raise ApprovalError(409, PENDING)
        await self.live.emit(
            [person.id],
            {
                "type": "link.requested",
                "request_id": str(request.id),
                "discord_name": name,
                "expires_at": request.expires_at.isoformat(),
            },
        )
        return request

    async def waiting(self, user: User) -> list[LinkRequest]:
        return await self.store.waiting_for(user.id, self._since())

    async def yours(self, user: User, request_id: UUID) -> LinkRequest:
        """A request that is waiting for `user`. Anyone else's looks like no request at all."""
        request = await self.store.get(request_id)
        if request is None or request.user_id != user.id:
            raise ApprovalError(404, "No such request")
        if request.status == "pending" and request.expires_at <= self.clock():
            await self.expire()
            request = await self.store.get(request_id) or request
        if request.status != "pending":
            raise ApprovalError(409, f"That request is {request.status}.")
        return request

    async def decide(
        self, decider: User, request_id: UUID, decision: str, proof: dict
    ) -> LinkRequest:
        request = await self.yours(decider, request_id)
        verifier = self.verifiers.get(str(proof.get("kind")))
        if verifier is None:
            raise ApprovalError(400, "That kind of proof isn't accepted.")
        try:
            await verifier.verify(decider, request, decision, proof)  # duck-typed: it reads `.id`
        except BadProof:
            raise ApprovalError(403, "Your device's signature didn't check out.") from None
        status = "approved" if decision == "approve" else "rejected"
        won = await self.store.settle(request.id, status, self._since(), self.clock())
        if won is None:  # decided or run out while the signature was checked
            raise ApprovalError(409, "That request is no longer waiting.")
        if status == "approved":
            await self.users.set_discord(won.user_id, won.discord_id)  # replaces an older account
            await self.outbox.dm_account(won.discord_id, DM_LINKED.format(name=decider.called))
        else:
            blocked = await self.store.rejections(won.discord_id) >= BLOCK_AT
            await self.outbox.dm_account(won.discord_id, DM_BLOCKED if blocked else DM_DECLINED)
        return won

    async def expire(self) -> int:
        """Requests past an hour end, and the account that asked is told by DM."""
        lapsed = await self.store.lapse(self._since(), self.clock())
        for request in lapsed:
            await self.outbox.dm_account(request.discord_id, DM_EXPIRED)
        return len(lapsed)

    async def unlink(self, user: User) -> None:
        if user.role == "owner":
            raise ApprovalError(409, OWNER_ACCOUNT)
        if user.discord_id is None:
            raise ApprovalError(409, NOT_LINKED)
        await self.users.set_discord(user.id, None)

    async def blocked(self) -> list[dict]:
        return await self.store.blocked(BLOCK_AT)

    async def clear(self, discord_id: str) -> bool:
        return await self.store.clear(discord_id) > 0


class MemoryDiscordLinks:
    def __init__(self):
        self.rows: dict[UUID, LinkRequest] = {}

    async def add(self, request):
        if any(
            r.discord_id == request.discord_id and r.status == "pending" for r in self.rows.values()
        ):
            return False
        self.rows[request.id] = request
        return True

    async def get(self, request_id):
        return self.rows.get(request_id)

    async def waiting_for(self, user_id, since):
        mine = [
            r for r in self.rows.values()
            if r.user_id == user_id and r.status == "pending" and r.created_at > since
        ]  # fmt: skip
        return sorted(mine, key=lambda r: r.created_at)

    async def settle(self, request_id, status, since, now):
        r = self.rows.get(request_id)
        if r is None or r.status != "pending" or r.created_at <= since:
            return None
        self.rows[request_id] = won = replace(r, status=status, decided_at=now)
        return won

    async def lapse(self, since, now):
        out = []
        for r in list(self.rows.values()):
            if r.status == "pending" and r.created_at <= since:
                self.rows[r.id] = done = replace(r, status="expired", decided_at=now)
                out.append(done)
        return out

    async def rejections(self, discord_id):
        return sum(
            1 for r in self.rows.values() if r.discord_id == discord_id and r.status == "rejected"
        )

    async def blocked(self, at_least):
        names: dict[str, tuple[str, int]] = {}
        for r in self.rows.values():
            if r.status == "rejected":
                names[r.discord_id] = (r.discord_name, names.get(r.discord_id, ("", 0))[1] + 1)
        return [
            {"discord_id": d, "discord_name": n, "rejections": c}
            for d, (n, c) in names.items()
            if c >= at_least
        ]

    async def clear(self, discord_id):
        gone = [
            i for i, r in self.rows.items() if r.discord_id == discord_id and r.status == "rejected"
        ]
        for i in gone:
            del self.rows[i]
        return len(gone)


COLUMNS = "id, discord_id, discord_name, user_id, status, created_at, decided_at"


class PgDiscordLinks:
    def __init__(self, pool):
        self._pool = pool

    async def add(self, r):
        got = await self._pool.fetchval(
            "INSERT INTO discord_link_requests (id, discord_id, discord_name, user_id, created_at)"
            " VALUES ($1, $2, $3, $4, $5)"
            " ON CONFLICT (discord_id) WHERE status = 'pending' DO NOTHING RETURNING id",
            r.id, r.discord_id, r.discord_name, r.user_id, r.created_at,
        )  # fmt: skip
        return got is not None

    async def get(self, request_id):
        row = await self._pool.fetchrow(
            f"SELECT {COLUMNS} FROM discord_link_requests WHERE id = $1", request_id
        )
        return LinkRequest(**row) if row else None

    async def waiting_for(self, user_id, since):
        rows = await self._pool.fetch(
            f"SELECT {COLUMNS} FROM discord_link_requests"
            " WHERE user_id = $1 AND status = 'pending' AND created_at > $2 ORDER BY created_at",
            user_id,
            since,
        )
        return [LinkRequest(**r) for r in rows]

    async def settle(self, request_id, status, since, now):
        row = await self._pool.fetchrow(
            "UPDATE discord_link_requests SET status = $2, decided_at = $4"
            f" WHERE id = $1 AND status = 'pending' AND created_at > $3 RETURNING {COLUMNS}",
            request_id, status, since, now,
        )  # fmt: skip
        return LinkRequest(**row) if row else None

    async def lapse(self, since, now):
        rows = await self._pool.fetch(
            "UPDATE discord_link_requests SET status = 'expired', decided_at = $2"
            f" WHERE status = 'pending' AND created_at <= $1 RETURNING {COLUMNS}",
            since,
            now,
        )
        return [LinkRequest(**r) for r in rows]

    async def rejections(self, discord_id):
        return await self._pool.fetchval(
            "SELECT count(*) FROM discord_link_requests"
            " WHERE discord_id = $1 AND status = 'rejected'",
            discord_id,
        )

    async def blocked(self, at_least):
        rows = await self._pool.fetch(
            "SELECT discord_id,"
            " (array_agg(discord_name ORDER BY created_at DESC))[1] AS discord_name,"
            " count(*)::int AS rejections FROM discord_link_requests WHERE status = 'rejected'"
            " GROUP BY discord_id HAVING count(*) >= $1 ORDER BY max(created_at) DESC",
            at_least,
        )
        return [dict(r) for r in rows]

    async def clear(self, discord_id):
        done = await self._pool.execute(
            "DELETE FROM discord_link_requests WHERE discord_id = $1 AND status = 'rejected'",
            discord_id,
        )
        return int(done.split()[-1])

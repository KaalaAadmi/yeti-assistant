"""Lists, shared and personal. Adding and ticking never ask. Removing an item from a shared list, or
deleting a shared list, is an approval in the `shared_lists` area. A personal list is the person's
own, so they change it at once (the question for Arnav is in docs/13-m6-plan.md).
"""

from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID, uuid4

from yeti.auth import User
from yeti.connectors.base import NeedsApproval, Refused, ToolResult

SHOPPING = "Shopping"
MAX_TEXT = 200
NO_LIST = "I can't find a list called {name}."
NO_ITEM = "I can't find that on {name}."


@dataclass(frozen=True)
class Item:
    id: UUID
    list_id: UUID
    text: str
    added_by: UUID | None
    done: bool = False


@dataclass(frozen=True)
class ListRow:
    id: UUID
    name: str
    shared: bool
    owner_id: UUID | None


class ListStore(Protocol):
    async def lists_for(self, user_id: UUID) -> list[ListRow]: ...  # shared, and the person's own
    async def make(self, row: ListRow) -> ListRow:
        """Insert, or return the list that already has that name for that owner."""
        ...

    async def items(self, list_id: UUID) -> list[Item]: ...
    async def add_item(self, item: Item) -> None: ...
    async def set_done(self, item_id: UUID, done: bool) -> None: ...
    async def remove_item(self, item_id: UUID) -> None: ...
    async def delete_list(self, list_id: UUID) -> None: ...
    async def delete_of(self, user_id: UUID) -> None: ...  # their personal lists


class MemoryLists:
    def __init__(self):
        self.rows: dict[UUID, ListRow] = {}
        self.all_items: dict[UUID, Item] = {}

    async def lists_for(self, user_id):
        return [r for r in self.rows.values() if r.shared or r.owner_id == user_id]

    async def make(self, row):
        same = next(
            (
                r
                for r in self.rows.values()
                if r.name.lower() == row.name.lower() and r.owner_id == row.owner_id
            ),
            None,
        )
        if same:
            return same
        self.rows[row.id] = row
        return row

    async def items(self, list_id):
        return [i for i in self.all_items.values() if i.list_id == list_id]

    async def add_item(self, item):
        self.all_items[item.id] = item

    async def set_done(self, item_id, done):
        self.all_items[item_id] = replace(self.all_items[item_id], done=done)

    async def remove_item(self, item_id):
        self.all_items.pop(item_id, None)

    async def delete_list(self, list_id):
        self.rows.pop(list_id, None)
        self.all_items = {k: i for k, i in self.all_items.items() if i.list_id != list_id}

    async def delete_of(self, user_id):
        for r in [r for r in self.rows.values() if r.owner_id == user_id]:
            await self.delete_list(r.id)


class PgLists:
    def __init__(self, pool):
        self._pool = pool

    async def lists_for(self, user_id):
        rows = await self._pool.fetch(
            "SELECT id, name, shared, owner_id FROM lists"
            " WHERE shared OR owner_id = $1 ORDER BY name",
            user_id,
        )
        return [ListRow(**dict(r)) for r in rows]

    async def make(self, row):
        got = await self._pool.fetchrow(
            "INSERT INTO lists (id, name, shared, owner_id) VALUES ($1,$2,$3,$4)"
            " ON CONFLICT DO NOTHING RETURNING id, name, shared, owner_id",
            row.id, row.name, row.shared, row.owner_id,
        )  # fmt: skip
        if got is None:  # the unique index on (lower(name), owner) said it exists
            got = await self._pool.fetchrow(
                "SELECT id, name, shared, owner_id FROM lists WHERE lower(name) = lower($1)"
                " AND owner_id IS NOT DISTINCT FROM $2",
                row.name, row.owner_id,
            )  # fmt: skip
        return ListRow(**dict(got))

    async def items(self, list_id):
        rows = await self._pool.fetch(
            "SELECT id, list_id, text, added_by, done FROM list_items WHERE list_id = $1"
            " ORDER BY created_at",
            list_id,
        )
        return [Item(**dict(r)) for r in rows]

    async def add_item(self, item):
        await self._pool.execute(
            "INSERT INTO list_items (id, list_id, text, added_by, done) VALUES ($1,$2,$3,$4,$5)",
            item.id, item.list_id, item.text, item.added_by, item.done,
        )  # fmt: skip

    async def set_done(self, item_id, done):
        await self._pool.execute("UPDATE list_items SET done = $2 WHERE id = $1", item_id, done)

    async def remove_item(self, item_id):
        await self._pool.execute("DELETE FROM list_items WHERE id = $1", item_id)

    async def delete_list(self, list_id):
        await self._pool.execute("DELETE FROM lists WHERE id = $1", list_id)

    async def delete_of(self, user_id):
        await self._pool.execute("DELETE FROM lists WHERE owner_id = $1", user_id)


class Lists:
    def __init__(self, store: ListStore):
        self.store = store
        self._house_list = False

    async def _lists_for(self, user_id: UUID) -> list[ListRow]:
        """The house's Shopping list is made on first use, so start-up needs no database call."""
        if not self._house_list:
            await self.store.make(ListRow(uuid4(), SHOPPING, True, None))
            self._house_list = True
        return await self.store.lists_for(user_id)

    async def _find(
        self, user: User, name: str | None, *, personal: bool = False
    ) -> ListRow | None:
        wanted = (name or SHOPPING).strip().lower()
        mine = await self._lists_for(user.id)
        named = [r for r in mine if r.name.lower() == wanted]
        # Your own list of that name comes before the house's, unless you said the house's.
        named.sort(key=lambda r: r.shared == (not personal))
        return named[0] if named else None

    async def _must(self, user: User, name: str | None, *, personal: bool = False) -> ListRow:
        found = await self._find(user, name, personal=personal)
        if found is None:
            raise Refused(NO_LIST.format(name=name or SHOPPING))
        return found

    async def add_item(
        self, user: User, text: str, name: str | None = None, personal: bool = False
    ) -> ToolResult:
        text = " ".join(text.split())
        if not text or len(text) > MAX_TEXT or user.id is None:
            raise Refused("I need the item, in under 200 characters.")
        found = await self._find(user, name, personal=personal)
        if found is None:  # a new list: yours when you say so, the house's otherwise
            found = await self.store.make(
                ListRow(
                    uuid4(),
                    (name or SHOPPING).strip()[:60],
                    not personal,
                    None if not personal else user.id,
                )
            )
        await self.store.add_item(Item(uuid4(), found.id, text, user.id))
        return ToolResult(f"Added {text} to {found.name}.", False)

    async def read(self, user: User, name: str | None = None, *, quiet: bool = False) -> ToolResult:
        """`quiet`: a shared channel. A personal list is counted and not read out."""
        found = await self._must(user, name)
        open_ = [i for i in await self.store.items(found.id) if not i.done]
        if quiet and not found.shared:
            return ToolResult(
                f"{found.name} has {len(open_)} open. The details are in the app.", False
            )
        if not open_:
            return ToolResult(f"{found.name} is empty.", False)
        return ToolResult(f"{found.name}: " + ", ".join(i.text for i in open_) + ".", False)

    async def open_texts(self, list_id: UUID) -> list[str]:
        return [i.text for i in await self.store.items(list_id) if not i.done]

    async def _item(self, found: ListRow, words: str, *, open_only: bool) -> Item:
        wanted = " ".join(words.lower().split())
        hits = [
            i
            for i in await self.store.items(found.id)
            if wanted in i.text.lower() and not (open_only and i.done)
        ]
        exact = [i for i in hits if i.text.lower() == wanted]
        if len(exact) == 1:
            return exact[0]
        if len(hits) != 1:
            raise Refused(
                NO_ITEM.format(name=found.name)
                if not hits
                else "More than one item matches. Say more."
            )
        return hits[0]

    async def mark_done(self, user: User, words: str, name: str | None = None) -> ToolResult:
        found = await self._must(user, name)
        item = await self._item(found, words, open_only=True)
        await self.store.set_done(item.id, True)
        return ToolResult(f"Ticked {item.text} on {found.name}.", False)

    async def remove_item(self, user: User, words: str, name: str | None = None) -> ToolResult:
        found = await self._must(user, name)
        item = await self._item(found, words, open_only=False)
        if found.shared:
            raise NeedsApproval(
                f"Remove {item.text} from the house's {found.name} list",
                {"server": "lists", "tool": "RemoveItem", "input": {"item_id": str(item.id)}},
            )
        await self.store.remove_item(item.id)
        return ToolResult(f"Removed {item.text} from {found.name}.", False)

    async def delete_list(self, user: User, name: str) -> ToolResult:
        found = await self._must(user, name)
        if found.shared:
            raise NeedsApproval(
                f"Delete the house's {found.name} list and everything on it",
                {"server": "lists", "tool": "DeleteList", "input": {"list_id": str(found.id)}},
            )
        await self.store.delete_list(found.id)
        return ToolResult(f"Deleted your {found.name} list.", False)

    async def approved(self, tool: str, given: dict) -> ToolResult:
        """Run once an approval is decided. The action is exactly what was stored."""
        match tool:
            case "RemoveItem":
                await self.store.remove_item(UUID(given["item_id"]))
                return ToolResult("Removed it from the list.", False)
            case "DeleteList":
                await self.store.delete_list(UUID(given["list_id"]))
                return ToolResult("Deleted the list.", False)
        raise Refused("That isn't something I can do to a list.")

    # --- for the app: your lists, with their items ---
    async def mine(self, user: User) -> list[tuple[ListRow, list[Item]]]:
        return [(r, await self.store.items(r.id)) for r in await self._lists_for(user.id)]

    async def tick(self, user: User, item_id: UUID, done: bool) -> None:
        for _, items in await self.mine(user):
            if any(i.id == item_id for i in items):
                return await self.store.set_done(item_id, done)
        raise Refused("That isn't on one of your lists.")

    async def add_for_app(self, user: User, list_id: UUID, text: str) -> None:
        if not any(r.id == list_id for r, _ in await self.mine(user)):
            raise Refused("That isn't one of your lists.")
        text = " ".join(text.split())
        if not text or len(text) > MAX_TEXT:
            raise Refused("I need the item, in under 200 characters.")
        await self.store.add_item(Item(uuid4(), list_id, text, user.id))

    async def delete_for_app(
        self, user: User, item_id: UUID, approvals, users
    ) -> dict[str, object]:
        found_list: ListRow | None = None
        found_item: Item | None = None
        for r, items in await self.mine(user):
            for i in items:
                if i.id == item_id:
                    found_list, found_item = r, i
                    break
            if found_list:
                break
        if not found_list or not found_item:
            raise Refused("That isn't on one of your lists.")
        if not found_list.shared:
            await self.store.remove_item(item_id)
            return {"deleted": True, "waiting_approval": False}

        owner = await users.by_role("owner")
        need = NeedsApproval(
            f"Remove {found_item.text} from the house's {found_list.name} list",
            {"server": "lists", "tool": "RemoveItem", "input": {"item_id": str(found_item.id)}},
        )
        approval = await approvals.request(
            user, owner or user, "shared_house", turn_id=None, need=need, area="shared_lists"
        )
        return {"deleted": False, "waiting_approval": True, "approval_id": str(approval.id)}

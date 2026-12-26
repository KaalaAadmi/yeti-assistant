"""Retains each of Arnav's `YETI/Memory/` notes once in the box's bank and records its link:
`python -m yeti.memory_import`, once on the box after the first sign-in. The vault stays the record
and nothing is written to it. Running it again adds nothing; after a lost bank it fills it again.
"""

# a one-off command with nothing else on its loop
# ruff: noqa: ASYNC240

import asyncio
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from yeti.auth import User
from yeti.memory import Memory
from yeti.memory_sync import FOLDER, LinkStore
from yeti.vault import split


async def run(vault: Path, memory: Memory, links: LinkStore, owner: User) -> int:
    held = {fact.id for fact in await memory.all_of(owner)}
    added = 0
    for file in sorted((vault / FOLDER).glob("*.md")):
        if file.is_symlink() or not file.is_file():
            continue
        path = FOLDER + file.name
        front, body = split(file.read_text(encoding="utf-8", errors="replace"))
        if not body.strip():
            continue
        doc = await links.doc_of(path) or str(uuid5(NAMESPACE_URL, path))
        if doc not in held:  # a note with no tag, or a mangled one, is `private`
            try:
                await memory.retain(owner, body.strip(), doc, front.get("tag"))
            except Exception as err:  # boundary: one refused note must not stop the rest
                print(f"NOT imported: {path} ({type(err).__name__})")  # never its text
                continue
            added += 1
        await links.set(path, doc)
    return added


async def main() -> int:
    from yeti.db import PgUserStore, connect
    from yeti.memory import HindsightBackend
    from yeti.memory_sync import PgLinks
    from yeti.settings import load_settings

    s = load_settings()
    if not s.hindsight_url:
        print("HINDSIGHT_URL is not set: there is no memory to import into.")
        return 1
    pool = await connect(s)
    owner = await PgUserStore(pool).by_role("owner")
    if owner is None:
        print("There is no owner yet: sign in once, then run this again.")
        return 1
    backend = HindsightBackend(s.hindsight_url, s.hindsight_api_key)
    memory = Memory(backend, production=not s.is_dev, llm_role=s.hindsight_role)
    added = await run(Path(s.obsidian_vault_path), memory, PgLinks(pool), owner)
    print(f"Imported {added} memory note(s).")
    await pool.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

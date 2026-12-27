"""Run inside core's container: `memory.py seed` puts a memory in the real Hindsight and checks it
refuses a card number; `memory.py check` finds it again (after a restore)."""

import asyncio
import os
import sys

from yeti.memory import HindsightBackend

BANK, FACT = "person-smoke", "Smoke drinks oolong tea."


async def main(what: str) -> int:
    memory = HindsightBackend(os.environ["HINDSIGHT_URL"], os.environ["HINDSIGHT_API_KEY"])
    if what == "seed":
        await memory.ensure_bank(BANK)
        await memory.retain(BANK, "smoke-fact", FACT, "private")
        try:
            await memory.retain(BANK, "card", "The card is 4111 1111 1111 1111.", "private")
            print("FAIL  Hindsight stored a card number")
            return 1
        except Exception as err:
            if "credit_card" not in str(err):
                raise
        print("ok    Hindsight refuses a card number")
        # a bank core never configured: the server's template alone must protect it
        await memory._client.acreate_bank("person-untouched", name="untouched")
        try:
            await memory._client.aretain("person-untouched", "The card is 4111 1111 1111 1111.")
            print("FAIL  a new bank stored a card number")
            return 1
        except Exception as err:
            if "credit_card" not in str(err):
                raise
        print("ok    a bank core never set up refuses one too")
    held = [f.text for f in await memory.facts(BANK, 10)]
    ok = held == [FACT] and FACT in " ".join(await memory.recall(BANK, "what tea", 2000, True))
    print(("ok    " if ok else "FAIL  ") + f"the memory is there ({what})")
    return 0 if ok else 1


sys.exit(asyncio.run(main(sys.argv[1])))

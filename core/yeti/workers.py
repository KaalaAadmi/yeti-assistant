"""The background loop: close idle conversations into memory, re-read the vault.

ponytail: one asyncio loop in core, not Procrastinate (Q27). Every step is wrapped, so a failure is
logged and tried again on the next round. The loop is cancelled when core stops.
"""

import asyncio
import logging
from datetime import UTC, datetime

log = logging.getLogger("yeti.workers")

SCAN_EVERY = 30
CLOSE_EVERY = 60


async def tick(app, now: datetime, *, close: bool, scan: bool) -> None:
    st = app.state
    if scan:
        try:
            result = await st.vault.scan()
            if st.vault_memory:
                await st.vault_memory.sync(result)
        except Exception:  # boundary: the vault being unreadable never stops the loop
            log.exception("Vault scan failed")
    if close:
        try:
            await st.closer.run_once(now)
        except Exception:
            log.exception("Closing conversations failed")


async def forever(app) -> None:
    n = 0
    while True:
        await tick(app, datetime.now(UTC), close=n % (CLOSE_EVERY // SCAN_EVERY) == 0, scan=True)
        n += 1
        await asyncio.sleep(SCAN_EVERY)

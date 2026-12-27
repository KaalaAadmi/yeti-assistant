"""What production checks before it takes a request, beyond what the settings can say alone."""

import asyncio
import logging

from yeti.embed import EMBED_ROLE
from yeti.models import FAST, PRIVATE, STT, TTS
from yeti.settings import BadSetting

log = logging.getLogger("yeti.startup")

NEEDED = (FAST, PRIVATE, EMBED_ROLE)  # every role the code calls; a test holds it to that
VOICE = (STT, TTS)
TRIES, PAUSE = 5, 3.0  # the gateway may still be starting beside core


async def check_roles(gateway) -> None:
    """Stops core unless LiteLLM lists what core calls. No speech role only turns voice off."""
    if gateway is None:
        raise BadSetting("there is no `litellm` credential, so no model can be asked")
    for attempt in range(1, TRIES + 1):
        try:
            served = await gateway.served()
            break
        except Exception as exc:  # boundary
            if attempt == TRIES:
                raise BadSetting(
                    f"LITELLM_BASE_URL: the gateway can't be asked ({type(exc).__name__})"
                ) from None
            await asyncio.sleep(PAUSE)
    if missing := [role for role in NEEDED if role not in served]:
        raise BadSetting(f"LiteLLM does not list {', '.join(missing)}")
    if missing := [role for role in VOICE if role not in served]:
        log.warning("Voice is off: LiteLLM does not list %s", ", ".join(missing))

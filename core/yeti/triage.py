"""Should YETI speak up in a channel where nobody addressed it? Rules first, then `yeti-fast`.

Most messages are dropped by the rules and never reach a model, which keeps free-tier limits safe.
"""

import re

from yeti.models import FAST, Gateway

MIN_WORDS = 4
# ponytail: a short keyword list. Good enough to cut most chatter; tune it from real use.
TOPICS = re.compile(
    r"\b(lights?|lamp|heating|bus|luas|dart|train|weather|rain|forecast|movie|film|show|episode|"
    r"music|song|shopping|list|fridge|vacuum|wifi|internet|download|recipe|dinner|calendar)\b",
    re.IGNORECASE,
)
QUESTION = re.compile(r"\?|^(who|what|when|where|why|how|is|are|can|does|do|will)\b", re.IGNORECASE)

PROMPT = (
    "You help decide whether a household assistant should join a chat. Reply with exactly YES if "
    "the message is a question or request the assistant could answer with the home, transport, "
    "weather, media or shopping tools. Reply NO for chatter, jokes or messages between people.\n\n"
    "Message: {message}"
)


def looks_answerable(message: str) -> bool:
    return (
        len(message.split()) >= MIN_WORDS
        and bool(QUESTION.search(message.strip()))
        and bool(TOPICS.search(message))
    )


async def should_reply(message: str, models: Gateway | None) -> bool:
    if models is None or not looks_answerable(message):
        return False
    answer, _ = await models.ask(PROMPT.format(message=message[:500]), wanted=FAST)
    return answer.strip().upper().startswith("YES")  # an apology or failure is never a YES

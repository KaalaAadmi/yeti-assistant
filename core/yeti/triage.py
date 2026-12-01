"""Should YETI speak up in a channel where nobody addressed it? `discord-triage.md` decides.

The model answers with JSON: `{"reply", "reason", "confidence"}`. Core speaks only when `reply` is
true and the confidence is at least 0.8; anything else, including a failed model call or an answer
that is not JSON, is silence. Short messages never reach the model, and the bot allows 30 triage
calls an hour, so free-tier limits stay safe.
"""

from yeti.models import FAST, Gateway
from yeti.prompts import Prompts, default_prompts, first_json

MIN_WORDS = 4
CONFIDENCE = 0.8


def verdict(answer: str) -> bool:
    """The model's reply to a yes or no. Silence unless it clearly says reply with enough
    confidence."""
    data = first_json(answer)
    if not isinstance(data, dict) or data.get("reply") is not True:
        return False
    confidence = data.get("confidence")
    return (
        isinstance(confidence, int | float)
        and not isinstance(confidence, bool)
        and confidence >= CONFIDENCE
    )


def triage_prompt(
    prompts: Prompts,
    message: str,
    *,
    author: str = "someone",
    channel_name: str = "unknown",
    recent: str = "none",
    already_replied: str = "no",
) -> str:
    return prompts.render(
        "discord-triage",
        {
            "author": author,
            "channel_name": channel_name,
            "message": message[:500],
            "recent": recent,
            "already_replied": already_replied,
        },
    )


async def should_reply(
    message: str, models: Gateway | None, *, author: str = "someone", prompts: Prompts | None = None
) -> bool:
    if models is None or len(message.split()) < MIN_WORDS:
        return False
    prompt = triage_prompt(prompts or default_prompts(), message, author=author)
    answer, _ = await models.ask(prompt, wanted=FAST)
    return verdict(answer)  # an apology or failure is not JSON, so it is never a yes

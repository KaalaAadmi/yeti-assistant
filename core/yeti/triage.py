"""Should YETI speak up in a channel where nobody addressed it? `discord-triage.md` decides.

The model answers with JSON: `{"reply", "reason", "confidence"}`. Core speaks only when `reply` is
true and the confidence is at least 0.8; anything else, including a failed model call or an answer
that is not JSON, is silence. Short messages never reach the model, and the bot allows 30 triage
calls an hour, so free-tier limits stay safe.
"""

from yeti.closing import BODY
from yeti.models import FAST, Gateway
from yeti.prompts import Prompts, default_prompts, first_json

MIN_WORDS = 4
CONFIDENCE = 0.8
RECENT_MESSAGE = 300  # characters kept of each recent message
RECENT_TOTAL = 2000  # characters kept of all of them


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


def recent_block(recent: list[tuple[str, str]]) -> str:
    """The channel's last messages, oldest first, as `name: text`. Each is cut to 300 characters and
    all of them to 2,000: when that is too much the oldest go first. Line breaks become spaces, so
    one message can't pose as several."""
    lines = [f"{name}: {' '.join(text.split())[:RECENT_MESSAGE]}" for name, text in recent]
    while lines and sum(len(x) + 1 for x in lines) > RECENT_TOTAL:
        lines.pop(0)
    return "\n".join(lines) or "none"


def triage_prompt(
    prompts: Prompts,
    message: str,
    *,
    author: str = "someone",
    channel_name: str = "unknown",
    recent: list[tuple[str, str]] = (),  # type: ignore[assignment]
    already_replied: bool = False,
) -> str:
    return prompts.render(
        "discord-triage",
        {
            "author": author,
            "channel_name": channel_name[:100],
            "message": message[:500],
            "recent": recent_block(list(recent)),
            "already_replied": "yes" if already_replied else "no",
        },
    )


async def should_reply(
    message: str,
    models: Gateway | None,
    *,
    author: str = "someone",
    channel_name: str = "unknown",
    recent: list[tuple[str, str]] = (),  # type: ignore[assignment]
    already_replied: bool = False,
    prompts: Prompts | None = None,
) -> bool:
    if models is None or len(message.split()) < MIN_WORDS:
        return False
    prompt = triage_prompt(
        prompts or default_prompts(),
        message,
        author=author,
        channel_name=channel_name,
        recent=recent,
        already_replied=already_replied,
    )
    private = any(BODY.search(t) for t in (message, *(said for _, said in recent)))
    answer, _ = await models.ask(prompt, wanted=FAST, private=private)
    return verdict(answer)  # an apology or failure is not JSON, so it is never a yes

"""What may be said aloud: at most two sentences and 40 words, no list, no markdown, no link.

Voice never truncates. A reply that doesn't fit is summarised by the model that wrote it and the
full text goes to the app. The scorer in `evals/` and the chat turn use the same limits.
"""

import re

DEMO = "(demo data)"
VOICE_SENTENCES, VOICE_WORDS = 2, 40
SPOKEN_NO = re.compile(r"(^\s*([-*•]|\d+[.)])\s)|[#*_`]|\]\(|https?://|www\.", re.M)
IN_THE_APP = "The details are in the app."
# Core's own words for the notices it adds (an approval that expired, an action that didn't run):
NOTICE_SHORT = "An earlier request didn't go through."
NOTICE_SPOKEN = f"{NOTICE_SHORT} {IN_THE_APP}"


def words_of(text: str) -> list[str]:
    return text.replace(DEMO, "").split()


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.replace(DEMO, "").strip()) if s])


def fits(text: str) -> bool:
    """True when this text can be spoken as it is."""
    return (
        bool(text.strip())
        and sentences(text) <= VOICE_SENTENCES
        and len(words_of(text)) <= VOICE_WORDS
        and not SPOKEN_NO.search(text.replace(DEMO, ""))
    )

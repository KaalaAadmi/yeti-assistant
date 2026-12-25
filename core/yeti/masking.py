"""Another person's private request, as anyone else reads it (Q52). Core masks it, so both apps and
the conversations API show the same."""

MASK = "Private request"


def mask_private(turn: dict, *, own: bool) -> dict:
    """Who asked, when, from where and the outcome stay. A turn with no data class yet (running,
    or crashed) counts as private: the class is only written when a turn finishes."""
    if own or turn["data_class"] not in ("private", None):
        return turn
    out = {**turn, "input_text": MASK, "reply_text": MASK, "masked": True}
    if "sources" in out:
        out["sources"] = []
    if "tool_calls" in out:
        out["tool_calls"] = []
    return out

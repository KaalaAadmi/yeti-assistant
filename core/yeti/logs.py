"""Keeps the live-stream ticket out of every log line.

`WS /v1/events?ticket=...` puts the ticket in the URL, and uvicorn logs URLs with their query
strings. A record factory sees every record from every logger, uvicorn's included, before any
handler does.
"""

import logging
import re

# also the code and state of a sign-in coming back
TICKET = re.compile(r"(ticket=|[?&]code=|[?&]state=)[^&\s\"']+")
_installed = False


def redact_tickets() -> None:
    """Idempotent: safe to call from every `create_app`."""
    global _installed
    if _installed:
        return
    _installed = True
    make = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = make(*args, **kwargs)
        try:
            text = record.getMessage()
        except Exception:  # a bad format string is the caller's bug; logging reports it later
            return record
        if not TICKET.search(text):
            return record

        def hide(value):
            return TICKET.sub(r"\1[redacted]", value) if isinstance(value, str) else value

        # in place first: uvicorn's access formatter unpacks the arguments
        if isinstance(record.args, tuple):
            record.args = tuple(map(hide, record.args))
        shown = record.getMessage()
        if hide(shown) != shown:  # the secret was split between the format and an argument
            record.msg, record.args = hide(shown), ()
        return record

    logging.setLogRecordFactory(factory)

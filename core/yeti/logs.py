"""Keeps tokens, codes and private words out of every log line.

A record factory sees every record from every logger, uvicorn's included, before any handler does.

- Tracebacks keep their frames and the kind of each exception, never its words. A pydantic error
  repeats its input, and a line of a private note matches no pattern, so nothing is matched: the
  words are dropped. An exception given to a log call is shown as its kind too.
- Tokens and sign-in codes are replaced wherever they appear (`WS /v1/events?ticket=...` puts one
  in a URL, and uvicorn logs URLs with their query strings).
"""

import logging
import re
import sys
import threading
import traceback

from yeti.credentials import CredentialsUnavailable
from yeti.prompts import PromptError
from yeti.settings import BadSetting, MissingSetting

# our own, written to be shown: they name a setting or a step, never a value
SAFE = (BadSetting, MissingSetting, CredentialsUnavailable, PromptError)

SECRETS = re.compile(
    r"(ticket=|[?&]code=|[?&]state=|(?:refresh_token|access_token|id_token|client_secret"
    r"|code_verifier)=|(?i:bearer)\s+)[^&\s\"']+"
)
JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*")
TRACEBACK = "Traceback (most recent call last)"
_installed = False


def redact(text: str) -> str:
    if TRACEBACK in text:  # formatted by someone else: its messages can't be told from its frames
        return "[traceback withheld]"
    return JWT.sub("[redacted]", SECRETS.sub(r"\1[redacted]", text))


def kind_of(exc: BaseException) -> str:
    name = type(exc).__name__
    return f"{name}: {redact(str(exc))}" if isinstance(exc, SAFE) else name


def safe_traceback(exc: BaseException, seen: set[int] | None = None) -> str:
    """What Python would print, without any exception's message or notes."""
    seen = set() if seen is None else seen
    if id(exc) in seen:
        return ""
    seen.add(id(exc))
    out = ""
    if exc.__cause__ is not None:
        out = safe_traceback(exc.__cause__, seen) + "\nwhich caused:\n\n"
    elif exc.__context__ is not None and not exc.__suppress_context__:
        out = safe_traceback(exc.__context__, seen) + "\nand while handling it:\n\n"
    if exc.__traceback__ is not None:
        out += f"{TRACEBACK}:\n" + "".join(traceback.format_tb(exc.__traceback__))
    out += kind_of(exc) + "\n"
    if isinstance(exc, BaseExceptionGroup):
        for one in exc.exceptions:
            out += "".join(f"  | {line}\n" for line in safe_traceback(one, seen).splitlines())
    return out


def _hide(value):
    if isinstance(value, BaseException):
        return kind_of(value)
    return redact(value) if isinstance(value, str) else value


def _print_safely(_type, exc, _tb=None) -> None:
    sys.stderr.write(safe_traceback(exc))


def print_unraisable(args) -> None:
    """What Python can only report (a failing `__del__`) keeps to the same rule."""
    if args.exc_value is not None:
        sys.stderr.write(safe_traceback(args.exc_value))


def redact_logs() -> None:
    """Idempotent: safe to call from every entry point."""
    global _installed
    if _installed:
        return
    _installed = True
    # a crash nobody caught is printed by Python itself, not through logging
    sys.excepthook = _print_safely
    threading.excepthook = lambda a: _print_safely(a.exc_type, a.exc_value)
    sys.unraisablehook = print_unraisable
    # the first two log every outbound URL: a search's words, a push token, a signed link. The
    # third logs about three lines a second for the tick; a failed job is still an ERROR
    for name in ("httpx", "httpx2", "procrastinate"):
        logging.getLogger(name).setLevel(logging.WARNING)
    make = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = make(*args, **kwargs)
        if record.exc_info and record.exc_info[1] is not None:
            # formatters print `exc_text` as it is; with no `exc_info`, nothing formats it again
            record.exc_text, record.exc_info = safe_traceback(record.exc_info[1]).rstrip(), None
        if record.name == "asyncio" and isinstance(record.msg, str):
            record.msg = record.msg.split("\n")[0]  # the rest is a repr of the task's exception
        # in place: uvicorn's access formatter unpacks the arguments
        if isinstance(record.args, tuple):
            record.args = tuple(map(_hide, record.args))
        elif isinstance(record.args, dict):
            record.args = {k: _hide(v) for k, v in record.args.items()}
        record.msg = kind_of(record.msg) if isinstance(record.msg, BaseException) else record.msg
        try:
            shown = record.getMessage()
        except Exception:  # a bad format string is the caller's bug; logging reports it later
            return record
        if redact(shown) != shown:  # split between the format and an argument
            record.msg, record.args = redact(shown), ()
        return record

    logging.setLogRecordFactory(factory)

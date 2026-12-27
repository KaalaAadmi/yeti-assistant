"""The live-stream ticket never reaches a log line, through the real uvicorn access log."""

import asyncio
import gc
import logging
import socket
import sys

import httpx2
import procrastinate
import procrastinate.testing
import pytest
import uvicorn
import websockets
from pydantic import BaseModel

from tests.memory import boot
from yeti.credentials import CredentialsUnavailable
from yeti.logs import print_unraisable as _installed_unraisable
from yeti.logs import redact_logs

TICKET = "tk-SECRET-0123456789"


async def app(scope, receive, send):
    if scope["type"] == "websocket":
        await receive()  # websocket.connect
        await send({"type": "websocket.accept"})
        await send({"type": "websocket.close", "code": 1000})
    elif scope["type"] == "http":
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def serve_and_visit(urls):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, log_level="info")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110  uvicorn exposes a flag, not an event
        await asyncio.sleep(0.01)
    try:
        for url in urls:
            async with websockets.connect(f"ws://127.0.0.1:{port}{url}") as ws:
                await ws.recv()
    except websockets.ConnectionClosed:
        pass
    finally:
        await asyncio.sleep(0.1)
        server.should_exit = True
        await task


async def test_the_access_log_line_for_the_events_socket_has_no_ticket(caplog):
    redact_logs()
    caplog.set_level(logging.INFO)
    await serve_and_visit([f"/v1/events?ticket={TICKET}"])
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("uvicorn")]
    assert any("/v1/events" in line for line in lines)  # it did log the connection
    assert not any(TICKET in line for line in lines)
    assert any("ticket=[redacted]" in line for line in lines)


def test_other_query_values_and_other_loggers_are_handled(caplog):
    redact_logs()
    redact_logs()  # twice is fine
    caplog.set_level(logging.INFO)
    logging.getLogger("yeti.x").info("GET /v1/events?ticket=%s&x=1", TICKET)
    logging.getLogger("yeti.x").info("called %s", "/v1/events?ticket=" + TICKET)
    text = caplog.text
    assert TICKET not in text
    assert "ticket=[redacted]&x=1" in text


def test_a_sign_in_code_and_state_never_reach_a_log(caplog):
    redact_logs()
    with caplog.at_level(logging.INFO):
        logging.getLogger("uvicorn.access").info(
            '%s "GET %s"',
            "1.2.3.4",
            "/v1/connect/google/callback?code=SECRETCODE&state=SECRETSTATE",
        )
    assert "SECRET" not in caplog.text and "callback?code=[redacted]" in caplog.text


def test_the_redacted_record_still_fits_uvicorns_access_formatter():
    from uvicorn.logging import AccessFormatter

    redact_logs()
    record = logging.getLogger("uvicorn.access").makeRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", "/v1/connect/google/callback?code=SECRET&state=SECRET", "1.1", 303),
        None,
    )
    line = AccessFormatter('%(client_addr)s "%(request_line)s" %(status_code)s').format(record)
    assert "SECRET" not in line and "code=[redacted]" in line and "303" in line


# --- exception text and tracebacks -----------------------------------------------------------

# a JWT in shape, assembled here so the secret scan has no literal to find
BEARER = ".".join(
    ["eyJ" + "hbGciOiJSUzI1NiJ9", "eyJ" + "zdWIiOiJhcm5hdiJ9", "c2lnbmF0dXJlLXNlY3JldA"]
)
REFRESH = "rt-SECRET-refresh-0123456789"
CODE = "4/0AdeuSECRET-google-code"
NOTE = "my SECRET biopsy results come on Friday"
LEAKS = (BEARER, REFRESH, CODE, NOTE, "SECRET", "c2lnbmF0dXJl")


def explode(*_args, **_kwargs):
    """Every way an exception carries text: its own, a cause, a context, a group, validation."""

    class Note(BaseModel):
        n: int

    try:
        try:
            Note(n=NOTE)
        except ValueError as bad:
            raise KeyError(f"refresh_token={REFRESH}") from bad
    except KeyError:
        inner = RuntimeError(f"Authorization: Bearer {BEARER}")
        raise ExceptionGroup(
            f"https://x/cb?code={CODE}", [inner, ValueError(f"{NOTE}\n  Input value: {NOTE}")]
        ) from None


def assert_clean(text: str, *expected: str):
    assert not [leak for leak in LEAKS if leak in text], text
    for word in expected:
        assert word in text, text


async def serve(app, *paths):
    """Real uvicorn, so its own error log is what is read. Returns once it has stopped."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, lifespan="on")
    )

    async def run():
        try:
            await server.serve()
        except SystemExit:  # how uvicorn ends a failed start-up
            pass

    task = asyncio.create_task(run())
    while not (server.started or task.done()):  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    async with httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http:
        for path in paths:
            assert (await http.get(path)).status_code == 500
    server.should_exit = True
    await task


async def test_a_route_that_fails_logs_where_but_not_what(make_settings, monkeypatch, caplog):
    client, *_ = boot(make_settings, monkeypatch)
    app = client.app

    @app.get("/boom")
    async def boom():
        explode()

    caplog.set_level(logging.INFO)
    await serve(app, "/boom")
    assert_clean(caplog.text, "Traceback", "explode", "ExceptionGroup", "RuntimeError", "KeyError")


async def test_a_worker_job_that_fails_logs_where_but_not_what(caplog):
    redact_logs()
    caplog.set_level(logging.DEBUG, "procrastinate")
    jobs = procrastinate.App(connector=procrastinate.testing.InMemoryConnector())

    @jobs.task(name="boom")
    async def boom():
        explode()

    async with jobs.open_async():
        await boom.defer_async()
        await jobs.run_worker_async(wait=False)
    assert_clean(caplog.text, "Traceback", "ExceptionGroup")


@pytest.mark.parametrize("where", ["yeti.main.seed_dev_users", "yeti.main.build_daily"])
async def test_a_failed_start_up_logs_where_but_not_what(make_settings, monkeypatch, caplog, where):
    client, *_ = boot(make_settings, monkeypatch)

    async def broken(*args, **kwargs):
        explode()

    monkeypatch.setattr(where, broken)
    caplog.set_level(logging.INFO)
    await serve(client.app)
    assert_clean(caplog.text, "ExceptionGroup", "explode", "startup failed")


def test_an_exception_given_to_a_log_line_is_only_its_kind(caplog):
    redact_logs()
    caplog.set_level(logging.INFO)
    log = logging.getLogger("yeti.x")
    log.warning("failed: %s", ValueError(NOTE))
    log.warning("failed: %(why)s", {"why": ValueError(NOTE)})
    log.error(ValueError(NOTE))
    log.warning("vault: %s", CredentialsUnavailable("bw sync timed out"))  # our own words stay
    log.info("sent Authorization: Bearer %s", BEARER)
    log.info("got %s and access_token=%s", BEARER, REFRESH)
    log.error("Traceback (most recent call last):\n  File x\nValueError: %s", NOTE)
    assert_clean(caplog.text, "ValueError", "bw sync timed out")


def test_a_lost_task_logs_nothing_it_carried(caplog):
    redact_logs()

    async def main():
        task = asyncio.create_task(asyncio.to_thread(explode))
        await asyncio.wait([task])
        del task
        gc.collect()

    caplog.set_level(logging.ERROR, "asyncio")
    asyncio.run(main())
    gc.collect()
    assert_clean(caplog.text, "never retrieved")


def test_a_crash_outside_logging_prints_no_message(capsys):
    redact_logs()
    try:
        explode()
    except ExceptionGroup:
        sys.excepthook(*sys.exc_info())
    assert_clean(capsys.readouterr().err, "Traceback", "ExceptionGroup", "RuntimeError")


async def test_an_outbound_call_logs_no_address(caplog):
    """A search's words, a push token and a signed link are all in the URL (review, S4)."""
    redact_logs()
    caplog.set_level(logging.INFO)
    answer = httpx2.MockTransport(lambda request: httpx2.Response(200))
    async with httpx2.AsyncClient(transport=answer) as client:
        await client.get("http://searxng.test/search", params={"q": "biopsy results"})
        await client.post("https://push.test/3/device/SECRETDEVICE")
    assert "biopsy" not in caplog.text and "SECRETDEVICE" not in caplog.text


def test_an_error_python_can_only_report_prints_no_message(capsys, monkeypatch):
    redact_logs()
    monkeypatch.setattr(sys, "unraisablehook", _installed_unraisable)

    class Leaky:
        def __del__(self):
            explode()

    Leaky()
    gc.collect()
    assert_clean(capsys.readouterr().err, "Traceback", "ExceptionGroup")


def test_the_every_second_job_does_not_fill_the_log():
    """About three lines a second would rotate the worker's log away in a day."""
    redact_logs()
    assert logging.getLogger("procrastinate").getEffectiveLevel() == logging.WARNING

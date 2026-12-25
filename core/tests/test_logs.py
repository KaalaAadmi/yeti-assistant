"""The live-stream ticket never reaches a log line, through the real uvicorn access log."""

import asyncio
import logging
import socket

import uvicorn
import websockets

from yeti.logs import redact_tickets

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
    redact_tickets()
    caplog.set_level(logging.INFO)
    await serve_and_visit([f"/v1/events?ticket={TICKET}"])
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("uvicorn")]
    assert any("/v1/events" in line for line in lines)  # it did log the connection
    assert not any(TICKET in line for line in lines)
    assert any("ticket=[redacted]" in line for line in lines)


def test_other_query_values_and_other_loggers_are_handled(caplog):
    redact_tickets()
    redact_tickets()  # twice is fine
    caplog.set_level(logging.INFO)
    logging.getLogger("yeti.x").info("GET /v1/events?ticket=%s&x=1", TICKET)
    logging.getLogger("yeti.x").info("called %s", "/v1/events?ticket=" + TICKET)
    text = caplog.text
    assert TICKET not in text
    assert "ticket=[redacted]&x=1" in text


def test_a_sign_in_code_and_state_never_reach_a_log(caplog):
    redact_tickets()
    with caplog.at_level(logging.INFO):
        logging.getLogger("uvicorn.access").info(
            '%s "GET %s"',
            "1.2.3.4",
            "/v1/connect/google/callback?code=SECRETCODE&state=SECRETSTATE",
        )
    assert "SECRET" not in caplog.text and "callback?code=[redacted]" in caplog.text


def test_the_redacted_record_still_fits_uvicorns_access_formatter():
    from uvicorn.logging import AccessFormatter

    redact_tickets()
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

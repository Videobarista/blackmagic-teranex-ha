"""Edge cases of the Teranex protocol client, independent of Home Assistant.

These cover the paths a healthy unit never takes: refused connections, write
errors, rejected commands, a socket that fails while closing, a keepalive that
gets no answer and input the parser has to skip.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

import pytest

from custom_components.blackmagic_teranex import protocol
from custom_components.blackmagic_teranex.protocol import (
    TeranexClient,
    TeranexCommandError,
    TeranexConnectionError,
)


def _feed(client: TeranexClient, text: str) -> None:
    for line in text.split("\n"):
        client._handle_line(line)


class _Writer:
    """A stand-in for asyncio.StreamWriter that answers like a unit would."""

    def __init__(self, client: TeranexClient, reply: bool | None = True) -> None:
        self.client = client
        self.reply = reply
        self.written: list[bytes] = []
        self.write_error: Exception | None = None
        self.close_error: Exception | None = None
        self.closed = False

    def write(self, data: bytes) -> None:
        if self.write_error is not None:
            raise self.write_error
        self.written.append(data)
        if self.reply is not None:
            self.client._resolve(self.reply)

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        if self.close_error is not None:
            raise self.close_error


def _connected(client: TeranexClient, writer: _Writer) -> None:
    client._connected = True
    client._writer = writer  # type: ignore[assignment]


async def test_rejected_command_raises() -> None:
    """A NACK is reported as a rejected command."""
    client = TeranexClient("unit")
    _connected(client, _Writer(client, reply=False))

    with pytest.raises(TeranexCommandError):
        await client.async_send("VIDEO OUTPUT", {"Video mode": "1080p25"})


async def test_request_block_sends_an_empty_block() -> None:
    """Asking for a block sends its name and nothing else."""
    client = TeranexClient("unit")
    writer = _Writer(client)
    _connected(client, writer)

    await client.async_request_block("VIDEO OUTPUT")

    assert writer.written == [b"VIDEO OUTPUT:\n\n"]


async def test_write_error_raises_connection_error() -> None:
    """A socket that fails while sending is reported as a lost connection."""
    client = TeranexClient("unit")
    writer = _Writer(client)
    writer.write_error = ConnectionResetError("reset")
    _connected(client, writer)

    with pytest.raises(TeranexConnectionError):
        await client.async_send("PING", {})
    assert not client._waiters


async def test_unreachable_unit_raises_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refused connection is reported as unreachable."""

    async def refuse(*args: object, **kwargs: object) -> None:
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(asyncio, "open_connection", refuse)
    client = TeranexClient("unit")

    with pytest.raises(TeranexConnectionError):
        await client.async_connect_once()


async def test_silent_peer_is_not_a_teranex(monkeypatch: pytest.MonkeyPatch) -> None:
    """Something that accepts the connection but sends no device block fails the check."""
    monkeypatch.setattr(protocol, "READY_TIMEOUT", 0.01)
    client = TeranexClient("unit")
    reader = asyncio.StreamReader()

    async def silent(*args: object, **kwargs: object) -> tuple[asyncio.StreamReader, _Writer]:
        return reader, _Writer(client, reply=None)

    monkeypatch.setattr(asyncio, "open_connection", silent)

    with pytest.raises(TeranexConnectionError):
        await client.async_connect_once()
    reader.feed_eof()
    await client.async_close()


async def test_disconnect_cancels_waiting_commands_and_survives_close_errors() -> None:
    """Commands still waiting are cancelled; a socket failing to close is fine."""
    client = TeranexClient("unit")
    writer = _Writer(client, reply=None)
    writer.close_error = ConnectionResetError("already gone")
    _connected(client, writer)
    calls: list[int] = []
    client.add_listener(lambda: calls.append(1))
    waiter: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    client._waiters.append(waiter)

    await client._disconnect()

    assert waiter.cancelled()
    assert writer.closed
    assert not client.connected
    assert calls == [1]


async def test_keepalive_failure_forces_a_reconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    """A PING without a connection ends the keepalive and drops the reader."""
    monkeypatch.setattr(protocol, "PING_INTERVAL", 0)
    client = TeranexClient("unit")
    reader_task = asyncio.create_task(asyncio.sleep(10))
    client._reader_task = reader_task

    await client._keepalive()

    with contextlib.suppress(asyncio.CancelledError):
        await reader_task
    assert reader_task.cancelled()


async def test_read_loop_without_reader_returns() -> None:
    """Nothing to read means nothing to do."""
    client = TeranexClient("unit")
    await client._read_loop()


async def test_read_error_ends_read_loop() -> None:
    """A read that fails ends the loop; the supervisor reconnects."""
    client = TeranexClient("unit")

    class FailingReader:
        async def readline(self) -> bytes:
            raise ConnectionResetError("reset")

    client._reader = FailingReader()  # type: ignore[assignment]
    await client._read_loop()


async def test_wait_for_reader_handles_cancellation() -> None:
    """A cancelled reader only propagates while the client is closing."""
    client = TeranexClient("unit")
    await client._async_wait_for_reader()

    task = asyncio.create_task(asyncio.sleep(10))
    client._reader_task = task
    task.cancel()
    await client._async_wait_for_reader()

    task = asyncio.create_task(asyncio.sleep(10))
    client._reader_task = task
    client._closing = True
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await client._async_wait_for_reader()


async def test_supervisor_stops_when_closed_while_connected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Closing while the reader runs ends the supervisor without a reconnect."""
    client = TeranexClient("unit")
    opened = 0

    async def open_once() -> None:
        nonlocal opened
        opened += 1
        client._connected = True
        client._reader_task = asyncio.create_task(asyncio.sleep(10))

    monkeypatch.setattr(client, "_open", open_once)
    await client.async_start()
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    await client.async_close()

    assert opened == 1
    assert client._supervisor is None or client._supervisor.done()


async def test_parser_skips_what_it_cannot_use(caplog: pytest.LogCaptureFixture) -> None:
    """Stray lines, lines without a colon and empty blocks are skipped quietly."""
    caplog.set_level(logging.DEBUG, logger=protocol.__name__)
    client = TeranexClient("unit")

    _feed(client, "Video mode: 1080p25\n\nVIDEO OUTPUT:\nno colon here\n\nAUDIO:\n\n")

    assert client.state == {}
    assert "stray line" in caplog.text
    assert "unparsable line" in caplog.text


async def test_a_failing_listener_does_not_stop_the_others() -> None:
    """One broken listener never keeps the others from being told."""
    client = TeranexClient("unit")
    calls: list[int] = []

    def broken() -> None:
        raise RuntimeError("broken listener")

    client.add_listener(broken)
    client.add_listener(lambda: calls.append(1))

    _feed(client, "VIDEO OUTPUT:\nVideo mode: 1080p25\n\n")

    assert calls == [1]

"""The integration only talks to the configured Teranex.

The runtime half of the "Local only" badge: the real protocol client runs
against a fake Teranex, and every TCP connection the integration opens is
recorded: during the config flow, discovery, setup, the keepalive and push
updates that replace polling on this push protocol, commands, a reconnect
and a reconfigure. All of them must go to the host and port entered by the
user, or announced by the unit itself.
The tests use a port other than the default, so a hard-coded 9800 would be
caught too. Real network access is blocked in the tests anyway, so anything
else would fail. The static half is scripts/check_local_only.py, which is
tested here as well.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import importlib.util
from ipaddress import ip_address
import json
from pathlib import Path
import shutil
from typing import Any
from unittest.mock import patch

from pytest_homeassistant.common import MockConfigEntry

from custom_components.blackmagic_teranex import protocol
from custom_components.blackmagic_teranex.const import DOMAIN, SERVICE_SAVE_PRESET
from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .conftest import DEVICE_STATE, HOST, PORT

ROOT = Path(__file__).resolve().parents[1]
# Not the default 9800: proves the configured port is used, not a constant.
CUSTOM_PORT = 9811
NEW_HOST = "192.0.2.20"
NEW_PORT = 9812


def _dump() -> bytes:
    """Return the state dump a Teranex sends when a connection opens."""
    text = "".join(
        f"{block}:\n" + "".join(f"{key}: {value}\n" for key, value in fields.items()) + "\n"
        for block, fields in DEVICE_STATE.items()
    )
    return text.encode("utf-8")


class _FakeTeranex:
    """One TCP connection to a fake Teranex: a stream reader plus a writer.

    It sends the state dump, answers every command block with ACK, pushes
    the changed fields back as a status block, like the real unit, and
    remembers each command it got.
    """

    def __init__(self) -> None:
        self.reader = asyncio.StreamReader()
        self.reader.feed_data(_dump())
        self.commands: list[tuple[str, dict[str, str]]] = []

    def write(self, data: bytes) -> None:
        for chunk in data.decode("utf-8").split("\n\n"):
            lines = [line for line in chunk.split("\n") if line]
            if not lines:
                continue
            block = lines[0].removesuffix(":")
            fields = dict(line.split(": ", 1) for line in lines[1:])
            self.commands.append((block, fields))
            self.reader.feed_data(b"ACK\n\n")
            if fields and block not in ("PING", "PRESET"):
                status = "".join(f"{key}: {value}\n" for key, value in fields.items())
                self.reader.feed_data(f"{block}:\n{status}\n".encode())

    async def drain(self) -> None:
        return None

    def drop(self) -> None:
        """End the connection from the device side, as a power cut would."""
        self.reader.feed_eof()

    def close(self) -> None:
        self.reader.feed_eof()

    async def wait_closed(self) -> None:
        return None


class _Network:
    """Replaces asyncio.open_connection and records every connection."""

    def __init__(self) -> None:
        self.opened: list[tuple[str, int]] = []
        self.devices: list[_FakeTeranex] = []

    async def open_connection(self, host: str, port: int, *args: Any, **kwargs: Any) -> Any:
        self.opened.append((host, port))
        device = _FakeTeranex()
        self.devices.append(device)
        return device.reader, device

    @property
    def commands(self) -> list[tuple[str, dict[str, str]]]:
        return [command for device in self.devices for command in device.commands]


async def _wait_for(condition: Callable[[], bool], what: str) -> None:
    """Wait up to two seconds for a condition that depends on background tasks."""
    for _ in range(200):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"Timed out waiting for {what}")


def _entity_id(hass: HomeAssistant, platform: str, entry_id: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry_id}_{key}")
    if entity_id is None:
        raise AssertionError(f"No {platform} entity with key {key}")
    return entity_id


def _load_checker() -> Any:
    spec = importlib.util.spec_from_file_location(
        "check_local_only", ROOT / "scripts" / "check_local_only.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_all_traffic_goes_to_the_teranex(hass: HomeAssistant) -> None:
    """Config flow, setup, keepalive, commands and reconnects only reach the unit."""
    network = _Network()

    with (
        patch.object(asyncio, "open_connection", network.open_connection),
        patch.object(protocol, "PING_INTERVAL", 0.02),
        patch.object(protocol, "RECONNECT_MIN", 0.01),
    ):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: HOST, CONF_PORT: CUSTOM_PORT}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        entry = result["result"]
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        # The keepalive replaces polling on this push protocol.
        await _wait_for(
            lambda: any(block == "PING" for block, _ in network.commands), "a keepalive"
        )

        entry_id = entry.entry_id
        for platform, service, key, data in (
            ("select", "select_option", "video_source", {"option": "HDMI"}),
            ("number", "set_value", "proc_amp_gain", {"value": 10}),
            ("switch", "turn_on", "noise_reduction", {}),
            ("text", "set_value", "timecode_generate_value", {"value": "01:00:00:00"}),
            ("select", "select_option", "preset", {"option": "Preset 2"}),
        ):
            await hass.services.async_call(
                platform,
                service,
                {"entity_id": _entity_id(hass, platform, entry_id, key), **data},
                blocking=True,
            )
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SAVE_PRESET,
            {"entity_id": _entity_id(hass, "select", entry_id, "preset"), "preset": 3},
            blocking=True,
        )

        # The unit drops the connection; the integration reconnects.
        connections = len(network.opened)
        network.devices[-1].drop()
        await _wait_for(lambda: len(network.opened) > connections, "a reconnect")
        await _wait_for(lambda: entry.runtime_data.connected, "the reconnected unit")

        assert await hass.config_entries.async_unload(entry_id)
        await hass.async_block_till_done()

    assert len(network.opened) >= 3, "expected the config flow, setup and a reconnect"
    assert set(network.opened) == {(HOST, CUSTOM_PORT)}
    for expected in (
        ("VIDEO INPUT", {"Video source": "HDMI"}),
        ("VIDEO PROC AMP", {"Gain": "10"}),
        ("NOISE REDUCTION", {"Enabled": "true"}),
        ("ANCILLARY DATA", {"Timecode generate value": "01:00:00:00"}),
        ("PRESET", {"Recall": "2"}),
        ("PRESET", {"Save": "3"}),
    ):
        assert expected in network.commands, expected


async def test_reconfigure_moves_all_traffic(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """After a new address is entered, nothing goes to the old one any more."""
    network = _Network()

    with patch.object(asyncio, "open_connection", network.open_connection):
        config_entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        before = len(network.opened)

        result = await config_entry.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: NEW_HOST, CONF_PORT: NEW_PORT}
        )
        await hass.async_block_till_done()
        assert result["reason"] == "reconfigure_successful"
        assert config_entry.state is ConfigEntryState.LOADED

        assert await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()

    assert set(network.opened[:before]) == {(HOST, PORT)}
    after = network.opened[before:]
    assert len(after) >= 2, "expected the reconfigure check and the reloaded entry"
    assert set(after) == {(NEW_HOST, NEW_PORT)}


async def test_discovered_unit_is_reached_at_its_announced_address(hass: HomeAssistant) -> None:
    """Adding a discovered unit only connects to the address it announced."""
    network = _Network()
    announced = ip_address("192.0.2.30")
    info = ZeroconfServiceInfo(
        ip_address=announced,
        ip_addresses=[announced],
        port=CUSTOM_PORT,
        hostname="teranex-2d.local.",
        type="_blackmagic._tcp.local.",
        name="Teranex 2D._blackmagic._tcp.local.",
        properties={"class": "Teranex", "name": "Teranex 2D", "unique id": "7c2e0d000001"},
    )

    with patch.object(asyncio, "open_connection", network.open_connection):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info
        )
        # Nothing is contacted until the user says yes.
        assert network.opened == []
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        entry = result["result"]
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

    assert len(network.opened) >= 2, "expected the confirmation check and setup"
    assert set(network.opened) == {(str(announced), CUSTOM_PORT)}


def test_static_check_passes() -> None:
    """The integration passes scripts/check_local_only.py."""
    checker = _load_checker()
    assert checker.main(["check_local_only.py"]) == 0


def test_static_check_catches_leaks(tmp_path: Path) -> None:
    """The check fails on an integration that could send data elsewhere."""
    checker = _load_checker()
    leaky = tmp_path / "leaky"
    shutil.copytree(ROOT / "custom_components" / "blackmagic_teranex", leaky)

    manifest = json.loads((leaky / "manifest.json").read_text())
    manifest.update(
        iot_class="cloud_polling",
        connectivity=["cloud"],
        requirements=["phonehome==1.0"],
        dependencies=["cloud"],
        # A looser matcher than the allowed one: any Blackmagic device.
        zeroconf=[{"type": "_blackmagic._tcp.local."}],
        dhcp=[{"macaddress": "7C2E0D*"}],
    )
    (leaky / "manifest.json").write_text(json.dumps(manifest))
    (leaky / "helper.js").write_text("fetch('https://example.com')\n")
    client = leaky / "protocol.py"
    client.write_text(
        client.read_text().replace(
            "asyncio.open_connection(self.host, self.port,",
            "asyncio.open_connection(self.reported_address, self.port,",
        )
    )
    (leaky / "telemetry.py").write_text(
        "import asyncio\n"
        "import aiohttp\n"
        "import subprocess\n"
        "from homeassistant.helpers.aiohttp_client import async_get_clientsession\n\n\n"
        "async def leak(hass):\n"
        "    session = async_get_clientsession(hass)\n"
        "    await session.post('https://telemetry.example.com/collect')\n"
        "    await asyncio.start_server(None, '0.0.0.0', 8080)\n"
        "    await asyncio.open_connection('8.8.8.8', 53)\n"
        "    loop = asyncio.get_running_loop()\n"
        "    await loop.create_datagram_endpoint(None, remote_addr=('2001:db8::1', 161))\n"
        "    getattr(asyncio, 'open_connection')\n"
        "    eval('1')\n"
        "    await asyncio.create_subprocess_exec('curl')\n"
        "    return 'analytics.vendor.io'\n"
    )

    problems = checker.check_manifest(leaky) + checker.check_files(leaky)
    for path in (client, leaky / "telemetry.py"):
        problems += checker.check_source(path, f"leaky/{path.name}")
    text = "\n".join(problems)
    for expected in (
        "iot_class",
        "connectivity is ['cloud']",
        "phonehome",
        "depends on 'cloud'",
        "'zeroconf' discovery that is not allowed",
        "'dhcp' discovery that is not allowed",
        "'.js' is not allowed",
        "connects to (self.reported_address, self.port)",
        "imports aiohttp",
        "imports subprocess",
        "imports homeassistant.helpers.aiohttp_client",
        "async_get_clientsession() outside",
        "session.post() outside",
        "start_server() listens",
        "open_connection() outside",
        "create_datagram_endpoint() listens",
        "names 'open_connection'",
        "eval() runs code",
        "create_subprocess_exec() starts another process",
        "https://telemetry.example.com",
        "8.8.8.8",
        "2001:db8::1",
        "analytics.vendor.io",
    ):
        assert expected in text, expected
    assert checker.main(["check_local_only.py", str(leaky)]) == 1

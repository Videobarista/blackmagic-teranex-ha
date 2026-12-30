"""Shared fixtures for the Blackmagic Teranex tests."""

from __future__ import annotations

from collections.abc import Callable, Generator, Mapping
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.blackmagic_teranex.const import (
    CONF_MODEL,
    CONF_SW_VERSION,
    DOMAIN,
)
from custom_components.blackmagic_teranex.protocol import TeranexConnectionError
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT

HOST = "192.0.2.10"
PORT = 9800

# A trimmed copy of a real Teranex 2D state dump. Controls only become
# available once the unit has reported their value, so every setting a test
# changes is in here.
DEVICE_STATE: dict[str, dict[str, str]] = {
    "PROTOCOL PREAMBLE": {"Version": "1.13"},
    "TERANEX DEVICE": {
        "Model name": "Teranex 2D",
        "Software Version": "0x00000001",
        "FPGA Version": "0x30",
    },
    "NETWORK CONFIG": {"Friendly name": "Test Teranex", "IP address": "3221225994"},
    "VIDEO INPUT": {"Video source": "SDI1", "Signal present": "true"},
    "VIDEO OUTPUT": {"Video mode": "1080p25", "Aspect ratio": "Anamorphic"},
    "VIDEO PROC AMP": {"Gain": "0"},
    "NOISE REDUCTION": {"Enabled": "false"},
    "AUDIO": {"AudioInLevel0": "0"},
    "ANCILLARY DATA": {"Timecode generate value": "00:00:00:00"},
    # A UHD output, so the aspect ranges differ from the HD fallback.
    "VARIABLE ASPECT RATIO": {
        "Variable Aspect Ratio size X left": "0.000000",
        "Variable Aspect Ratio size Y left": "-67.000000",
        "Variable Aspect Ratio pos Y left": "-12.000000",
        "Variable Aspect Ratio trim Y left": "0",
        "Variable Aspect Ratio zoom/crop": "false",
        "Variable Aspect Ratio last output width": "3840",
        "Variable Aspect Ratio last output height": "2160",
    },
    "PRESET": {f"PresetName{index}": f"Preset {index + 1}" for index in range(6)},
}


class FakeClient:
    """Stand-in for TeranexClient that never touches the network."""

    instances: list[FakeClient] = []
    online: bool = True

    def __init__(self, host: str, port: int = PORT) -> None:
        """Start in the state the class-level switches describe."""
        self.host = host
        self.port = port
        self.connected = FakeClient.online
        self.state: dict[str, dict[str, str]] = (
            {block: dict(fields) for block, fields in DEVICE_STATE.items()}
            if FakeClient.online
            else {}
        )
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.send_error: Exception | None = None
        self.closed = False
        self._listeners: list[Callable[[], None]] = []
        FakeClient.instances.append(self)

    @property
    def model(self) -> str | None:
        """Return the reported model name."""
        return self.get("TERANEX DEVICE", "Model name")

    def get(self, block: str, key: str) -> str | None:
        """Return one reported value."""
        return self.state.get(block, {}).get(key)

    def block(self, block: str) -> Mapping[str, str]:
        """Return a whole reported block."""
        return self.state.get(block, {})

    def add_listener(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Register a state listener."""
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback)

    def notify(self) -> None:
        """Fire the listeners, as the real client does after a status block."""
        for callback in list(self._listeners):
            callback()

    async def async_start(self) -> None:
        """Start without blocking, like the real client."""

    async def async_wait_ready(self, timeout: float) -> bool:
        """Report whether the first dump arrived."""
        return self.connected

    async def async_send(self, block: str, fields: Mapping[str, str]) -> None:
        """Record a command, or fail the way the test asks for."""
        if self.send_error is not None:
            raise self.send_error
        if not self.connected:
            raise TeranexConnectionError(f"Not connected to {self.host}")
        self.sent.append((block, dict(fields)))

    async def async_close(self) -> None:
        """Record that the client was closed."""
        self.closed = True


@pytest.fixture
def fake_client() -> Generator[type[FakeClient]]:
    """Replace the protocol client used by the integration."""
    FakeClient.instances = []
    FakeClient.online = True
    with patch("custom_components.blackmagic_teranex.TeranexClient", FakeClient):
        yield FakeClient


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry as the config flow creates it."""
    data: dict[str, Any] = {
        CONF_HOST: HOST,
        CONF_PORT: PORT,
        CONF_NAME: "Test Teranex",
        CONF_MODEL: "Teranex 2D",
        CONF_SW_VERSION: "0x00000001",
    }
    return MockConfigEntry(
        domain=DOMAIN,
        title="Test Teranex",
        unique_id=f"{HOST}:{PORT}",
        data=data,
    )

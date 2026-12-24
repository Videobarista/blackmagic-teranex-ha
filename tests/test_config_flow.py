"""Tests for the Blackmagic Teranex config flow."""

from __future__ import annotations

from collections.abc import Generator
from ipaddress import ip_address
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.blackmagic_teranex.const import (
    CONF_MODEL,
    CONF_SW_VERSION,
    CONF_VIDEO_MODES,
    DOMAIN,
)
from custom_components.blackmagic_teranex.protocol import TeranexConnectionError
from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_USER, SOURCE_ZEROCONF
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .conftest import DEVICE_STATE, HOST, PORT

# Made-up values in the shape a Teranex announces (TEST-NET address, MAC).
DISCOVERED_HOST = "192.0.2.30"
HARDWARE_ID = "7c2e0d000001"


def _discovery(
    host: str = DISCOVERED_HOST, port: int | None = PORT, **properties: Any
) -> ZeroconfServiceInfo:
    """Build the announcement Home Assistant passes to the flow."""
    txt: dict[str, Any] = {
        "txtvers": "1",
        "name": "Teranex 2D",
        "class": "Teranex",
        "protocol version": "1.13",
        "unique id": HARDWARE_ID,
    }
    txt.update(properties)
    return ZeroconfServiceInfo(
        ip_address=ip_address(host),
        ip_addresses=[ip_address(host)],
        port=port,
        hostname="teranex-2d.local.",
        type="_blackmagic._tcp.local.",
        name="Teranex 2D._blackmagic._tcp.local.",
        properties=txt,
    )


async def _discover(hass: HomeAssistant, info: ZeroconfServiceInfo) -> Any:
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info
    )


class ProbeClient:
    """Stand-in for the one-shot connection the config flow makes."""

    reachable: bool = True
    closed: int = 0

    def __init__(self, host: str, port: int) -> None:
        """Remember the address."""
        self.host = host
        self.port = port

    async def async_connect_once(self) -> None:
        """Succeed or fail depending on the class switch."""
        if not ProbeClient.reachable:
            raise TeranexConnectionError("unreachable")

    def get(self, block: str, key: str) -> str | None:
        """Return one value from the sample dump."""
        return DEVICE_STATE.get(block, {}).get(key)

    async def async_close(self) -> None:
        """Count closes, which must happen on success and failure alike."""
        ProbeClient.closed += 1


@pytest.fixture(autouse=True)
def probe_client() -> Generator[type[ProbeClient]]:
    """Replace the client the config flow uses."""
    ProbeClient.reachable = True
    ProbeClient.closed = 0
    with patch(
        "custom_components.blackmagic_teranex.config_flow.TeranexClient", ProbeClient
    ):
        yield ProbeClient


@pytest.fixture(autouse=True)
def no_setup() -> Generator[AsyncMock]:
    """Keep the flow tests from setting up the integration itself."""
    with patch(
        "custom_components.blackmagic_teranex.async_setup_entry", return_value=True
    ) as mock_setup:
        yield mock_setup


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    """A reachable unit is added, with its identity stored in the entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: f" {HOST} ", CONF_PORT: PORT}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test Teranex"
    assert result["data"] == {
        CONF_HOST: HOST,
        CONF_PORT: PORT,
        CONF_NAME: "Test Teranex",
        CONF_MODEL: "Teranex 2D",
        CONF_SW_VERSION: "0x00000001",
    }
    assert result["result"].unique_id == f"{HOST}:{PORT}"
    assert ProbeClient.closed == 1


async def test_user_flow_cannot_connect_then_recovers(
    hass: HomeAssistant, probe_client: type[ProbeClient]
) -> None:
    """An unreachable unit shows an error and the user can try again."""
    probe_client.reachable = False
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert probe_client.closed == 1

    probe_client.reachable = True
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The same address cannot be added twice."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_without_friendly_name_uses_model(
    hass: HomeAssistant,
) -> None:
    """A unit without a friendly name is titled after its model."""
    with patch.dict(DEVICE_STATE, {"NETWORK CONFIG": {}}):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Teranex 2D"
    assert CONF_NAME not in result["data"]


async def test_reconfigure_changes_address(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A new address is stored once the unit answers on it."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.20", CONF_PORT: PORT}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data[CONF_HOST] == "192.0.2.20"
    assert config_entry.unique_id == f"192.0.2.20:{PORT}"
    assert config_entry.data[CONF_MODEL] == "Teranex 2D"


async def test_reconfigure_cannot_connect_keeps_old_address(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    probe_client: type[ProbeClient],
) -> None:
    """A typo or unreachable address never replaces a working one."""
    config_entry.add_to_hass(hass)
    probe_client.reachable = False
    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.21", CONF_PORT: PORT}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert config_entry.data[CONF_HOST] == HOST


async def test_reconfigure_rejects_address_of_other_unit(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Two entries can never end up pointing at the same unit."""
    config_entry.add_to_hass(hass)
    other = MockConfigEntry(
        domain=DOMAIN,
        title="Other Teranex",
        unique_id=f"192.0.2.30:{PORT}",
        data={CONF_HOST: "192.0.2.30", CONF_PORT: PORT},
    )
    other.add_to_hass(hass)

    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.30", CONF_PORT: PORT}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_HOST] == HOST


async def test_options_flow_sets_output_formats(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """The output format list is stored trimmed and without empty items."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_VIDEO_MODES: " 1080p25, 1080i50 ,, "}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {CONF_VIDEO_MODES: ["1080p25", "1080i50"]}


@pytest.mark.parametrize("host", ["http://192.0.2.10/", "192.0.2.10 extra", "", "a/b"])
async def test_user_flow_rejects_invalid_host(
    hass: HomeAssistant, probe_client: type[ProbeClient], host: str
) -> None:
    """Anything that is not a plain host is refused before connecting."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: host, CONF_PORT: PORT}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: "invalid_host"}
    assert probe_client.closed == 0


@pytest.mark.parametrize("port", [0, 65536])
async def test_user_flow_rejects_invalid_port(hass: HomeAssistant, port: int) -> None:
    """Ports outside 1-65535 are refused by the form itself."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: HOST, CONF_PORT: port}
        )


async def test_reconfigure_rejects_invalid_host(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Reconfigure refuses a malformed host and keeps the old one."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "http://192.0.2.20", CONF_PORT: PORT}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: "invalid_host"}
    assert config_entry.data[CONF_HOST] == HOST


@pytest.mark.parametrize("modes", ["1080p25\nPRESET:\nSave: 1", "1080p25, 1080i50: x", " , "])
async def test_options_flow_rejects_invalid_formats(
    hass: HomeAssistant, config_entry: MockConfigEntry, modes: str
) -> None:
    """Format names with line breaks, colons or nothing at all are refused."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_VIDEO_MODES: modes}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_VIDEO_MODES: "invalid_video_mode"}
    assert config_entry.options == {}


async def test_discovery_asks_one_question_and_adds_the_unit(hass: HomeAssistant) -> None:
    """A discovered unit is added with one confirmation, under its hardware ID."""
    result = await _discover(hass, _discovery())
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"
    assert result["description_placeholders"] == {
        "name": "Teranex 2D",
        "host": DISCOVERED_HOST,
    }
    # Nothing to fill in: just a question.
    assert result.get("data_schema") is None or not result["data_schema"].schema

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test Teranex"
    assert result["result"].unique_id == HARDWARE_ID
    assert result["data"][CONF_HOST] == DISCOVERED_HOST
    assert result["data"][CONF_PORT] == PORT
    assert result["data"][CONF_MODEL] == "Teranex 2D"


async def test_discovery_cannot_connect_shows_error(hass: HomeAssistant) -> None:
    """If the unit stops answering before the user confirms, nothing is added."""
    result = await _discover(hass, _discovery())
    ProbeClient.reachable = False
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    ProbeClient.reachable = True
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_discovery_without_port_uses_default(hass: HomeAssistant) -> None:
    """An announcement without a port falls back to 9800."""
    result = await _discover(hass, _discovery(port=None))
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["data"][CONF_PORT] == 9800


async def test_discovery_follows_new_address(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A known unit that moved to a new address is updated, not offered again."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, unique_id=HARDWARE_ID)

    result = await _discover(hass, _discovery())
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_HOST] == DISCOVERED_HOST


async def test_discovery_moves_hand_added_entry_to_hardware_id(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A unit added by hand is recognised by its address and follows it from then on."""
    config_entry.add_to_hass(hass)

    result = await _discover(hass, _discovery(host=HOST))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.unique_id == HARDWARE_ID
    assert config_entry.data[CONF_HOST] == HOST


async def test_discovery_respects_ignore(hass: HomeAssistant) -> None:
    """A unit the user chose to ignore is not offered again."""
    MockConfigEntry(domain=DOMAIN, source=SOURCE_IGNORE, unique_id=HARDWARE_ID).add_to_hass(
        hass
    )
    result = await _discover(hass, _discovery())
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("info", "reason"),
    [
        (_discovery(**{"unique id": ""}), "invalid_discovery_info"),
        (_discovery(**{"unique id": "not-a-mac"}), "invalid_discovery_info"),
        (_discovery(port=70000), "invalid_discovery_info"),
        (_discovery(host="2001:db8::30"), "not_ipv4_address"),
    ],
)
async def test_discovery_rejects_bad_announcements(
    hass: HomeAssistant, info: ZeroconfServiceInfo, reason: str
) -> None:
    """Announcements without a usable hardware ID, port or IPv4 address are dropped."""
    result = await _discover(hass, info)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_discovery_accepts_mac_with_colons(hass: HomeAssistant) -> None:
    """A hardware ID written with colons or capitals maps to the same unique ID."""
    result = await _discover(hass, _discovery(**{"unique id": "7C:2E:0D:00:00:01"}))
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["result"].unique_id == HARDWARE_ID


async def test_discovery_limits_announced_name(hass: HomeAssistant) -> None:
    """The announced name is only shown, and kept to a sensible length."""
    result = await _discover(hass, _discovery(name="X" * 200))
    assert result["description_placeholders"]["name"] == "X" * 64


async def test_user_flow_aborts_for_discovered_unit(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Adding a discovered unit again by hand is refused."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, unique_id=HARDWARE_ID)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_keeps_hardware_id(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """A discovered unit keeps its hardware ID when its address is changed by hand."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, unique_id=HARDWARE_ID)

    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.40", CONF_PORT: PORT}
    )
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.unique_id == HARDWARE_ID
    assert config_entry.data[CONF_HOST] == "192.0.2.40"


async def test_reconfigure_rejects_address_of_discovered_unit(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Another entry's address is refused, also when that entry uses a hardware ID."""
    config_entry.add_to_hass(hass)
    other = MockConfigEntry(
        domain=DOMAIN,
        unique_id=HARDWARE_ID,
        data={CONF_HOST: DISCOVERED_HOST, CONF_PORT: PORT},
    )
    other.add_to_hass(hass)

    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: DISCOVERED_HOST, CONF_PORT: PORT}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_HOST] == HOST

"""Diagnostics for the Blackmagic Teranex integration.

A download holds the entry, its options and everything the unit last reported,
block by block, exactly as the unit spelled it. That shows what a model and
firmware really send, which is how differences from the manual are found.

Diagnostics are meant to be shared in public issues, so the address, the
hardware ID and the network settings the unit reports are redacted.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import TeranexConfigEntry
from .protocol import BLOCK_NETWORK

REDACTED = "**REDACTED**"

# The entry stores the address the user entered or the unit announced.
TO_REDACT = {CONF_HOST}

# Values of the network block that stay readable; the rest are addresses,
# masks, gateways and other details of the user's network.
NETWORK_KEEP = {"Friendly name"}


def _redact_network(fields: dict[str, str]) -> dict[str, str]:
    """Return the network block with everything but the unit's name hidden."""
    return {key: value if key in NETWORK_KEEP else REDACTED for key, value in fields.items()}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TeranexConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    client = entry.runtime_data
    reported = {block: dict(fields) for block, fields in client.state.items()}
    if BLOCK_NETWORK in reported:
        reported[BLOCK_NETWORK] = _redact_network(reported[BLOCK_NETWORK])

    return {
        "entry": {
            "title": entry.title,
            # A hardware ID (MAC address) or the address; both identify the unit.
            "unique_id": REDACTED if entry.unique_id else None,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "connection": {
            "connected": client.connected,
            "port": client.port,
        },
        "reported": reported,
    }

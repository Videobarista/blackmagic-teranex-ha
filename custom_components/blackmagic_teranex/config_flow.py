"""Config flow for the Blackmagic Teranex integration."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    CONF_MODEL,
    CONF_SW_VERSION,
    CONF_VIDEO_MODES,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_VIDEO_MODES,
    DOMAIN,
)
from .protocol import BLOCK_DEVICE, BLOCK_NETWORK, TeranexClient, TeranexConnectionError

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): cv.port,
    }
)

# A hostname, IPv4 or IPv6 address: letters, digits, dots, hyphens and colons.
# Anything else (spaces, a URL, a path) is refused before a connection is tried.
_HOST = re.compile(r"[A-Za-z0-9.:-]{1,253}")

# The hardware ID a Teranex announces over mDNS: its MAC address, 12 hex digits.
_HARDWARE_ID = re.compile(r"[0-9a-f]{12}")

# Longest unit name taken from an announcement; it is only shown in the UI.
_MAX_NAME_LENGTH = 64

# Output format names as the Teranex reports them, such as 1080p25 or 1080PsF24.
_VIDEO_MODE = re.compile(r"[0-9A-Za-z.]{2,16}")


def _clean_host(raw: str) -> str | None:
    """Return the host without surrounding spaces, or None when it is not valid."""
    host = raw.strip()
    return host if _HOST.fullmatch(host) else None


def _unique_id(host: str, port: int) -> str:
    """Build the unique ID for a unit added by hand.

    The Teranex reports no serial number or MAC address over its control
    protocol, so for a unit added by hand the address is the only identifier
    available. Once the unit is discovered, its announced hardware ID takes
    over (see _hardware_id). Entities are keyed on the config entry ID either
    way, so changing the unique ID or the address keeps every entity, its
    history and its automations intact.
    """
    return f"{host}:{port}"


def _hardware_id(properties: dict[str, Any]) -> str | None:
    """Return the hardware ID from an mDNS announcement, or None when invalid.

    A Teranex announces its MAC address as the "unique id" TXT property. It
    stays the same when the unit gets a new IP address, which lets Home
    Assistant follow the unit to that address.
    """
    raw = str(properties.get("unique id", "")).strip().lower().replace(":", "")
    return raw if _HARDWARE_ID.fullmatch(raw) else None


def _is_hardware_id(unique_id: str | None) -> bool:
    """Return True when a unique ID is a hardware ID rather than an address."""
    return unique_id is not None and _HARDWARE_ID.fullmatch(unique_id) is not None


async def _async_probe(host: str, port: int) -> dict[str, str]:
    """Connect once, read the initial dump and return the unit's identity.

    The identity is stored in the config entry, so the device keeps its name,
    model and firmware in Home Assistant while the unit is switched off.
    Raises TeranexConnectionError when the device cannot be reached.
    """
    client = TeranexClient(host, port)
    try:
        await client.async_connect_once()
        identity = {
            CONF_NAME: client.get(BLOCK_NETWORK, "Friendly name"),
            CONF_MODEL: client.get(BLOCK_DEVICE, "Model name"),
            CONF_SW_VERSION: client.get(BLOCK_DEVICE, "Software Version"),
        }
    finally:
        await client.async_close()
    return {key: value for key, value in identity.items() if value}


class TeranexConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow."""

    VERSION = 1

    def __init__(self) -> None:
        """Start without a discovered unit."""
        self._discovered_host = ""
        self._discovered_port = DEFAULT_PORT
        self._discovered_name = DEFAULT_NAME

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TeranexOptionsFlow:
        """Return the options flow."""
        return TeranexOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host and verify we can talk to it."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = _clean_host(user_input[CONF_HOST])
            port = user_input.get(CONF_PORT, DEFAULT_PORT)

            if host is None:
                errors[CONF_HOST] = "invalid_host"
            else:
                await self.async_set_unique_id(_unique_id(host, port))
                self._abort_if_unique_id_configured()
                # A discovered unit is stored under its hardware ID instead.
                self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
                try:
                    identity = await _async_probe(host, port)
                except TeranexConnectionError:
                    errors["base"] = "cannot_connect"
                else:
                    title = identity.get(CONF_NAME) or identity.get(CONF_MODEL) or DEFAULT_NAME
                    return self.async_create_entry(
                        title=title,
                        data={CONF_HOST: host, CONF_PORT: port, **identity},
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input or {}
            ),
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a Teranex that announced itself on the network.

        Home Assistant only starts this step for a _blackmagic._tcp
        announcement with class Teranex (see manifest.json). The unit is
        identified by its hardware ID, so a known unit that moved to a new
        IP address is updated in place instead of being offered again.
        """
        if discovery_info.ip_address.version != 4:
            return self.async_abort(reason="not_ipv4_address")
        hardware_id = _hardware_id(discovery_info.properties)
        port = discovery_info.port or DEFAULT_PORT
        if hardware_id is None or not 0 < port < 65536:
            return self.async_abort(reason="invalid_discovery_info")
        host = str(discovery_info.ip_address)

        # Units added by hand before discovery existed are stored under their
        # address. Move such an entry to the hardware ID, so it follows the
        # unit from now on, and do not offer the unit a second time.
        for entry in self._async_current_entries(include_ignore=False):
            if not _is_hardware_id(entry.unique_id) and entry.data.get(CONF_HOST) == host:
                self.hass.config_entries.async_update_entry(entry, unique_id=hardware_id)
                return self.async_abort(reason="already_configured")

        await self.async_set_unique_id(hardware_id)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})

        name = str(discovery_info.properties.get("name", "")).strip()
        self._discovered_name = name[:_MAX_NAME_LENGTH] or DEFAULT_NAME
        self._discovered_host = host
        self._discovered_port = port
        self.context["title_placeholders"] = {"name": self._discovered_name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask whether to add the discovered unit; nothing else to choose."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host, port = self._discovered_host, self._discovered_port
            try:
                identity = await _async_probe(host, port)
            except TeranexConnectionError:
                errors["base"] = "cannot_connect"
            else:
                title = identity.get(CONF_NAME) or self._discovered_name
                return self.async_create_entry(
                    title=title,
                    data={CONF_HOST: host, CONF_PORT: port, **identity},
                )

        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={
                "name": self._discovered_name,
                "host": self._discovered_host,
            },
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of an existing Teranex.

        Reached through the three-dot menu on the integration entry. The new
        address is only stored after a successful connection, so a typo can
        never leave a working entry pointing at nothing.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = _clean_host(user_input[CONF_HOST])
            port = user_input.get(CONF_PORT, DEFAULT_PORT)

            if host is None:
                errors[CONF_HOST] = "invalid_host"
            elif self._is_in_use_by_other_entry(entry, host, port):
                return self.async_abort(reason="already_configured")
            else:
                try:
                    identity = await _async_probe(host, port)
                except TeranexConnectionError:
                    errors["base"] = "cannot_connect"
                else:
                    # A hardware ID stays: it belongs to the unit, not the address.
                    unique_id = (
                        entry.unique_id
                        if _is_hardware_id(entry.unique_id)
                        else _unique_id(host, port)
                    )
                    return self.async_update_reload_and_abort(
                        entry,
                        unique_id=unique_id,
                        data_updates={CONF_HOST: host, CONF_PORT: port, **identity},
                    )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input or dict(entry.data)
            ),
            errors=errors,
        )

    def _is_in_use_by_other_entry(self, entry: ConfigEntry, host: str, port: int) -> bool:
        """Return True when another entry already owns this address."""
        return any(
            other.entry_id != entry.entry_id
            and (
                other.unique_id == _unique_id(host, port)
                or (
                    other.data.get(CONF_HOST) == host
                    and other.data.get(CONF_PORT, DEFAULT_PORT) == port
                )
            )
            for other in self._async_current_entries(include_ignore=False)
        )


class TeranexOptionsFlow(OptionsFlowWithReload):
    """Let the user narrow the list of output formats.

    Saving reloads the entry, so the new list takes effect straight away.
    """

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the output format list as comma separated values."""
        errors: dict[str, str] = {}
        if user_input is not None:
            modes = [
                mode.strip()
                for mode in user_input[CONF_VIDEO_MODES].split(",")
                if mode.strip()
            ]
            if modes and all(_VIDEO_MODE.fullmatch(mode) for mode in modes):
                return self.async_create_entry(data={CONF_VIDEO_MODES: modes})
            errors[CONF_VIDEO_MODES] = "invalid_video_mode"

        current = self.config_entry.options.get(
            CONF_VIDEO_MODES, list(DEFAULT_VIDEO_MODES)
        )
        default = (
            user_input[CONF_VIDEO_MODES] if user_input is not None else ", ".join(current)
        )
        schema = vol.Schema({vol.Required(CONF_VIDEO_MODES, default=default): str})
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)

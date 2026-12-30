"""Tests for the Gold-tier pieces: translations, icons, errors and diagnostics."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import re
from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.blackmagic_teranex import PLATFORMS
from custom_components.blackmagic_teranex.const import DOMAIN
from custom_components.blackmagic_teranex.diagnostics import (
    REDACTED,
    async_get_config_entry_diagnostics,
)
from custom_components.blackmagic_teranex.protocol import (
    TeranexCommandError,
    TeranexConnectionError,
    TeranexInvalidValueError,
)
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms

from .conftest import HOST, FakeClient

INTEGRATION = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN
STRINGS = json.loads((INTEGRATION / "strings.json").read_text(encoding="utf-8"))
ICONS = json.loads((INTEGRATION / "icons.json").read_text(encoding="utf-8"))
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _entity_id(hass: HomeAssistant, domain: str, entry: MockConfigEntry, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert entity_id is not None
    return entity_id


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _shape(node: Any) -> Any:
    """Return the keys of a translation file, with the placeholders of each text."""
    if isinstance(node, dict):
        return {key: _shape(value) for key, value in node.items()}
    return sorted(_PLACEHOLDER.findall(node))


# ---------------------------------------------------------------------------
# Translation and icon files
# ---------------------------------------------------------------------------


_REFERENCE = re.compile(r"\[%key:component::" + DOMAIN + r"::(.+)%\]")


def _resolve(node: Any) -> Any:
    """Return strings.json with its references to its own texts filled in.

    Home Assistant only resolves references when it builds core, so a custom
    integration ships translations/en.json with the texts written out.
    """
    if isinstance(node, dict):
        return {key: _resolve(value) for key, value in node.items()}
    if match := _REFERENCE.fullmatch(node):
        target: Any = STRINGS
        for part in match.group(1).split("::"):
            target = target[part]
        return _resolve(target)
    return node


def test_english_translation_matches_strings() -> None:
    """translations/en.json is strings.json with its references written out."""
    english = json.loads((INTEGRATION / "translations" / "en.json").read_text(encoding="utf-8"))
    assert english == _resolve(STRINGS)
    assert not _REFERENCE.search(json.dumps(english))


def test_flow_texts_are_not_copied() -> None:
    """A flow text used twice is a reference, as hassfest asks."""
    seen: dict[tuple[str, str], str] = {}
    for flow in ("config", "options"):
        for step_id, step in STRINGS.get(flow, {}).get("step", {}).items():
            texts = {"description": step.get("description")}
            for kind in ("data", "data_description"):
                texts |= {f"{kind}.{key}": text for key, text in step.get(kind, {}).items()}
            for name, text in texts.items():
                if not text or _REFERENCE.fullmatch(text):
                    continue
                kind = name.split(".")[0]
                where = f"{flow}.{step_id}.{name}"
                assert (kind, text) not in seen, f"{where} copies {seen[(kind, text)]}"
                seen[(kind, text)] = where


def test_dutch_translation_is_complete() -> None:
    """Every English text has a Dutch one, with the same placeholders."""
    dutch = json.loads((INTEGRATION / "translations" / "nl.json").read_text(encoding="utf-8"))
    assert _shape(dutch) == _shape(STRINGS)


def test_every_icon_belongs_to_a_translated_entity() -> None:
    """icons.json only names entities and actions that exist."""
    for platform, keys in ICONS["entity"].items():
        for key in keys:
            assert key in STRINGS["entity"][platform], f"{platform}.{key}"
    assert set(ICONS["services"]) == set(STRINGS["services"])


def test_brand_folder_holds_only_images() -> None:
    """Home Assistant's checks accept nothing in brand/ but the images it uses."""
    allowed = {
        f"{prefix}{kind}{size}.png"
        for prefix in ("", "dark_")
        for kind in ("icon", "logo")
        for size in ("", "@2x")
    }
    brand = INTEGRATION / "brand"
    present = {path.name for path in brand.iterdir()}
    assert present <= allowed, present - allowed
    assert {"icon.png", "icon@2x.png"} <= present


def test_manifest_declares_category_and_connectivity() -> None:
    """The Marketplace files the integration under media, reached over the network."""
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    assert manifest["categories"] == ["media_entertainment"]
    assert manifest["connectivity"] == ["network"]


def test_every_platform_limits_parallel_updates() -> None:
    """Each platform declares PARALLEL_UPDATES."""
    for platform in PLATFORMS:
        module = importlib.import_module(f"custom_components.{DOMAIN}.{platform.value}")
        assert module.PARALLEL_UPDATES == 0, platform


def test_code_holds_no_icons_or_fixed_names() -> None:
    """Names and icons come from strings.json and icons.json only."""
    for path in INTEGRATION.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "_attr_icon" not in source, path.name
        assert "icon=" not in source, path.name
        assert "_attr_name =" not in source, path.name


async def test_every_entity_has_a_translated_name(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """All entities, enabled or not, are named through a translation key."""
    await _setup(hass, config_entry)
    entries = er.async_entries_for_config_entry(er.async_get(hass), config_entry.entry_id)

    assert entries
    for entry in entries:
        assert entry.translation_key, entry.entity_id
        assert entry.translation_key in STRINGS["entity"][entry.domain], entry.entity_id


async def test_audio_outputs_are_numbered_from_one(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Output channel 1 is AudioOut0; the name counts from one."""
    await _setup(hass, config_entry)
    state = hass.states.get(_entity_id(hass, "select", config_entry, "audio_out_0"))

    assert state is not None
    assert state.attributes["friendly_name"] == "Test Teranex Audio output 1"


# ---------------------------------------------------------------------------
# Translated errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "raised", "key"),
    [
        (TeranexInvalidValueError("line break"), ServiceValidationError, "invalid_value"),
        (TeranexCommandError("NACK"), HomeAssistantError, "command_rejected"),
        (TeranexConnectionError("gone"), HomeAssistantError, "not_responding"),
    ],
)
async def test_errors_are_translated(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    error: Exception,
    raised: type[HomeAssistantError],
    key: str,
) -> None:
    """Every failure the user sees has a translated message."""
    await _setup(hass, config_entry)
    fake_client.instances[0].send_error = error
    gain = _entity_id(hass, "number", config_entry, "proc_amp_gain")

    with pytest.raises(raised) as caught:
        await hass.services.async_call(
            "number", "set_value", {"entity_id": gain, "value": 10}, blocking=True
        )

    assert caught.value.translation_domain == DOMAIN
    assert caught.value.translation_key == key
    assert key in STRINGS["exceptions"]
    expected = set(_PLACEHOLDER.findall(STRINGS["exceptions"][key]["message"]))
    assert set(caught.value.translation_placeholders or {}) == expected


async def test_unknown_preset_is_a_translated_validation_error(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A preset that is not on the unit is refused before anything is sent."""
    await _setup(hass, config_entry)
    platform = next(
        platform
        for platform in async_get_platforms(hass, DOMAIN)
        if platform.domain == "select"
    )
    preset = platform.entities[_entity_id(hass, "select", config_entry, "preset")]

    with pytest.raises(ServiceValidationError) as caught:
        await preset.async_select_option("Preset 9")

    assert caught.value.translation_key == "unknown_preset"
    assert caught.value.translation_placeholders == {"preset": "Preset 9"}
    assert fake_client.instances[0].sent == []


# ---------------------------------------------------------------------------
# Odd values from the unit
# ---------------------------------------------------------------------------


async def test_odd_values_show_as_unknown(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Values the unit cannot mean never show as a wrong number.

    A control goes unavailable, so nobody adjusts it from a made-up starting
    point; a sensor shows unknown.
    """
    await _setup(hass, config_entry)
    client = fake_client.instances[0]
    client.state["VIDEO PROC AMP"]["Gain"] = "loud"
    client.state["VIDEO OUTPUT"]["Video mode"] = "1080p25"
    client.state["VARIABLE ASPECT RATIO"]["Variable Aspect Ratio size X left"] = "inf"
    client.state["VARIABLE ASPECT RATIO"]["Variable Aspect Ratio last output height"] = "tall"
    client.state["NETWORK CONFIG"]["IP address"] = "not an address"
    client.notify()
    await hass.async_block_till_done()

    gain = hass.states.get(_entity_id(hass, "number", config_entry, "proc_amp_gain"))
    size_x = hass.states.get(_entity_id(hass, "number", config_entry, "aspect_size_x"))
    size_y = hass.states.get(_entity_id(hass, "number", config_entry, "aspect_size_y"))
    assert gain is not None and gain.state == STATE_UNAVAILABLE
    assert size_x is not None and size_x.state == STATE_UNAVAILABLE
    # An unusable output height gives no range, so no guessed one either.
    assert size_y is not None and size_y.state == STATE_UNAVAILABLE

    registry = er.async_get(hass)
    ip_entity = _entity_id(hass, "sensor", config_entry, "ip_address")
    registry.async_update_entity(ip_entity, disabled_by=None)
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    client = fake_client.instances[-1]
    client.state["NETWORK CONFIG"]["IP address"] = "not an address"
    client.notify()
    await hass.async_block_till_done()
    ip_state = hass.states.get(ip_entity)
    assert ip_state is not None and ip_state.state == STATE_UNKNOWN


async def test_switch_turns_off(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Turning a setting off sends false; the unit then reports the result."""
    await _setup(hass, config_entry)
    switch = _entity_id(hass, "switch", config_entry, "noise_reduction")

    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)

    assert fake_client.instances[0].sent == [("NOISE REDUCTION", {"Enabled": "false"})]
    state = hass.states.get(switch)
    assert state is not None and state.state in (STATE_OFF, STATE_UNKNOWN)


async def test_timecode_reports_detected(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """The unit spells present timecode as Detected, and missing timecode as None."""
    await _setup(hass, config_entry)
    timecode = _entity_id(hass, "binary_sensor", config_entry, "timecode_present")
    client = fake_client.instances[0]

    for reported, expected in (("Detected", "on"), ("None", "off")):
        client.state["VIDEO INPUT"]["Timecode present"] = reported
        client.notify()
        await hass.async_block_till_done()
        state = hass.states.get(timecode)
        assert state is not None and state.state == expected


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


async def test_diagnostics_hide_the_network(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A download shows what the unit reports, without its address or network."""
    await _setup(hass, config_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    text = json.dumps(diagnostics)

    assert HOST not in text
    assert config_entry.unique_id is not None
    assert config_entry.unique_id not in text
    assert diagnostics["entry"]["unique_id"] == REDACTED
    assert diagnostics["entry"]["data"]["host"] == REDACTED
    assert diagnostics["connection"] == {"connected": True, "port": config_entry.data["port"]}

    network = diagnostics["reported"]["NETWORK CONFIG"]
    assert network["Friendly name"] == "Test Teranex"
    assert network["IP address"] == REDACTED
    # Everything else is passed on exactly as the unit spelled it.
    assert diagnostics["reported"]["VIDEO INPUT"] == {
        "Video source": "SDI1",
        "Signal present": "true",
    }


async def test_diagnostics_while_unit_is_off(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """With the unit off there is nothing reported yet, and nothing breaks."""
    fake_client.online = False
    await _setup(hass, config_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)

    assert diagnostics["connection"]["connected"] is False
    assert diagnostics["reported"] == {}

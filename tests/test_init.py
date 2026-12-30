"""Tests for setting up and tearing down the Blackmagic Teranex integration."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.blackmagic_teranex.const import (
    CONF_MODEL,
    CONF_SW_VERSION,
    CONF_VIDEO_MODES,
    DOMAIN,
    SERVICE_SAVE_PRESET,
)
from custom_components.blackmagic_teranex.protocol import (
    TeranexCommandError,
    TeranexConnectionError,
    TeranexInvalidValueError,
)
from homeassistant.auth.models import User
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_PORT,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import DEVICE_STATE, HOST, PORT, FakeClient


def _entity_id(hass: HomeAssistant, domain: str, entry: MockConfigEntry, key: str) -> str:
    """Look an entity up by its unique ID, independent of its display name."""
    entity_id = er.async_get(hass).async_get_entity_id(
        domain, DOMAIN, f"{entry.entry_id}_{key}"
    )
    assert entity_id is not None
    return entity_id


def _device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    """Return the single device the config entry owns."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    return devices[0]


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_while_unit_is_off(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A switched-off unit sets up fine and shows as disconnected."""
    fake_client.online = False
    await _setup(hass, config_entry)

    assert config_entry.state is ConfigEntryState.LOADED

    connection = hass.states.get(_entity_id(hass, "binary_sensor", config_entry, "connection"))
    assert connection is not None
    assert connection.state == STATE_OFF

    model = hass.states.get(_entity_id(hass, "sensor", config_entry, "model_name"))
    assert model is not None
    assert model.state == STATE_UNAVAILABLE

    device = _device(hass, config_entry)
    assert device.name == "Test Teranex"
    assert device.model == "Teranex 2D"
    assert device.sw_version == "0x00000001"


async def test_setup_while_unit_is_on(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A reachable unit shows its live state."""
    await _setup(hass, config_entry)

    connection = hass.states.get(_entity_id(hass, "binary_sensor", config_entry, "connection"))
    assert connection is not None
    assert connection.state == STATE_ON

    model = hass.states.get(_entity_id(hass, "sensor", config_entry, "model_name"))
    assert model is not None
    assert model.state == "Teranex 2D"

    video_input = hass.states.get(_entity_id(hass, "select", config_entry, "video_source"))
    assert video_input is not None
    assert video_input.state == "SDI1"
    assert "SDI1" in video_input.attributes["options"]


async def test_new_firmware_is_remembered(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A changed identity is stored in the entry and device, without a reload."""
    await _setup(hass, config_entry)
    client = fake_client.instances[0]

    client.state["TERANEX DEVICE"]["Software Version"] = "0x80000ab"
    client.notify()
    await hass.async_block_till_done()

    assert config_entry.data[CONF_SW_VERSION] == "0x80000ab"
    device = _device(hass, config_entry)
    assert device.sw_version == "0x80000ab"
    assert len(fake_client.instances) == 1
    assert config_entry.state is ConfigEntryState.LOADED


async def test_changing_options_reloads(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """New output formats take effect through a reload by the options flow."""
    await _setup(hass, config_entry)

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_VIDEO_MODES: "1080p25"}
    )
    await hass.async_block_till_done()

    assert config_entry.options == {CONF_VIDEO_MODES: ["1080p25"]}
    assert len(fake_client.instances) == 2
    assert fake_client.instances[0].closed
    assert config_entry.state is ConfigEntryState.LOADED


async def test_no_update_listener(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """The flows reload by themselves; Home Assistant 2026.12 refuses a listener too."""
    await _setup(hass, config_entry)

    assert not config_entry.update_listeners


async def test_reconfigure_reloads_running_entry_once(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A running entry moves to the new address with a single, clean reload."""
    await _setup(hass, config_entry)

    result = await config_entry.start_reconfigure_flow(hass)
    with patch(
        "custom_components.blackmagic_teranex.config_flow._async_probe",
        new=AsyncMock(return_value={CONF_MODEL: "Teranex 2D"}),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.0.2.20", CONF_PORT: PORT}
        )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert config_entry.state is ConfigEntryState.LOADED
    assert [client.host for client in fake_client.instances] == [HOST, "192.0.2.20"]
    assert "update listener" not in caplog.text


async def test_unload_closes_connection(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Unloading closes the connection to the unit."""
    await _setup(hass, config_entry)

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.NOT_LOADED
    assert fake_client.instances[0].closed


async def test_save_preset_action(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """The save_preset action reaches the unit through the Preset entity."""
    await _setup(hass, config_entry)
    preset = _entity_id(hass, "select", config_entry, "preset")

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SAVE_PRESET,
        {"entity_id": preset, "preset": 3},
        blocking=True,
    )

    assert fake_client.instances[0].sent == [("PRESET", {"Save": "3"})]


async def test_save_preset_on_other_select_does_nothing(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Targeting a different Teranex select sends nothing to the unit."""
    await _setup(hass, config_entry)
    video_input = _entity_id(hass, "select", config_entry, "video_source")

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SAVE_PRESET,
        {"entity_id": video_input, "preset": 3},
        blocking=True,
    )

    assert fake_client.instances[0].sent == []


async def test_save_preset_is_admin_only(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    hass_admin_user: User,
) -> None:
    """Only an administrator may overwrite a preset; other users never reach the unit.

    The refused user is an ordinary one who may control every entity, so the
    refusal comes from save_preset being admin only, not from missing rights.
    """
    await _setup(hass, config_entry)
    preset = _entity_id(hass, "select", config_entry, "preset")
    client = fake_client.instances[0]
    operator = await hass.auth.async_create_user("Operator", group_ids=["system-users"])
    assert not operator.is_admin

    # The same user may recall a preset: entity control is allowed.
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": preset, "option": "Preset 2"},
        blocking=True,
        context=Context(user_id=operator.id),
    )
    assert client.sent == [("PRESET", {"Recall": "2"})]
    client.sent.clear()

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SAVE_PRESET,
            {"entity_id": preset, "preset": 2},
            blocking=True,
            context=Context(user_id=operator.id),
        )
    assert client.sent == []

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SAVE_PRESET,
        {"entity_id": preset, "preset": 2},
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    assert client.sent == [("PRESET", {"Save": "2"})]


async def test_controls_wait_for_reported_values(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Controls stay unavailable until the unit reports their value; sensors say unknown."""
    fake_client.online = False
    await _setup(hass, config_entry)
    client = fake_client.instances[0]
    client.connected = True
    client.notify()
    await hass.async_block_till_done()

    controls = [
        ("select", "video_source"),
        ("select", "preset"),
        ("number", "proc_amp_gain"),
        ("switch", "noise_reduction"),
        ("text", "timecode_generate_value"),
    ]
    for platform, key in controls:
        state = hass.states.get(_entity_id(hass, platform, config_entry, key))
        assert state is not None and state.state == STATE_UNAVAILABLE, key
    sensor = hass.states.get(_entity_id(hass, "sensor", config_entry, "input_video_mode"))
    assert sensor is not None and sensor.state == STATE_UNKNOWN
    connection = hass.states.get(_entity_id(hass, "binary_sensor", config_entry, "connection"))
    assert connection is not None and connection.state == STATE_ON

    client.state = {block: dict(fields) for block, fields in DEVICE_STATE.items()}
    client.notify()
    await hass.async_block_till_done()

    for platform, key in controls:
        state = hass.states.get(_entity_id(hass, platform, config_entry, key))
        assert state is not None and state.state != STATE_UNAVAILABLE, key
    # The active preset is never reported, so the select is available but unknown.
    preset = hass.states.get(_entity_id(hass, "select", config_entry, "preset"))
    assert preset is not None and preset.state == STATE_UNKNOWN

    # A command only ever carries the value that was chosen.
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": _entity_id(hass, "number", config_entry, "proc_amp_gain"), "value": 5},
        blocking=True,
    )
    assert client.sent == [("VIDEO PROC AMP", {"Gain": "5"})]


@pytest.mark.parametrize(
    "error",
    [
        TeranexConnectionError("connection dropped"),
        TeranexCommandError("NACK"),
    ],
)
async def test_failed_command_raises(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    fake_client: type[FakeClient],
    error: Exception,
) -> None:
    """A dropped connection or a rejected value surfaces as an error."""
    await _setup(hass, config_entry)
    fake_client.instances[0].send_error = error
    gain = _entity_id(hass, "number", config_entry, "proc_amp_gain")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": gain, "value": 10}, blocking=True
        )


async def test_number_scaling(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Audio level is sent in tenths of a decibel."""
    await _setup(hass, config_entry)
    level = er.async_get(hass).async_get_entity_id(
        "number", DOMAIN, f"{config_entry.entry_id}_audio_input_level"
    )
    assert level is not None

    await hass.services.async_call(
        "number", "set_value", {"entity_id": level, "value": -3}, blocking=True
    )

    assert fake_client.instances[0].sent == [("AUDIO", {"AudioInLevel0": "-30"})]


async def test_aspect_ranges_follow_output_format(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Aspect ranges use the output size the unit reports."""
    await _setup(hass, config_entry)

    size_x = hass.states.get(_entity_id(hass, "number", config_entry, "aspect_size_x"))
    assert size_x is not None
    assert size_x.attributes["min"] == -3840
    assert size_x.attributes["max"] == 3840

    trim_y = hass.states.get(_entity_id(hass, "number", config_entry, "aspect_trim_y"))
    assert trim_y is not None
    assert trim_y.attributes["max"] == 1080

    pos_y = hass.states.get(_entity_id(hass, "number", config_entry, "aspect_position_y"))
    assert pos_y is not None
    assert float(pos_y.state) == -12


async def test_aspect_controls_wait_for_output_size(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Without a reported output size there is no range to offer, so no guess."""
    fake_client.online = False
    await _setup(hass, config_entry)
    client = fake_client.instances[0]
    client.connected = True
    client.state = {
        "VARIABLE ASPECT RATIO": {"Variable Aspect Ratio size Y left": "0"},
    }
    client.notify()
    await hass.async_block_till_done()

    entity_id = _entity_id(hass, "number", config_entry, "aspect_size_y")
    size_y = hass.states.get(entity_id)
    assert size_y is not None
    assert size_y.state == STATE_UNAVAILABLE

    client.state["VARIABLE ASPECT RATIO"]["Variable Aspect Ratio last output height"] = "1080"
    client.notify()
    await hass.async_block_till_done()

    size_y = hass.states.get(entity_id)
    assert size_y is not None
    assert float(size_y.state) == 0
    assert size_y.attributes["min"] == -1080
    assert size_y.attributes["max"] == 1080


async def test_aspect_value_is_sent(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Setting an aspect value sends the left field, which a 2D acts on."""
    await _setup(hass, config_entry)
    size_y = _entity_id(hass, "number", config_entry, "aspect_size_y")

    await hass.services.async_call(
        "number", "set_value", {"entity_id": size_y, "value": -67}, blocking=True
    )

    assert fake_client.instances[0].sent == [
        ("VARIABLE ASPECT RATIO", {"Variable Aspect Ratio size Y left": "-67"})
    ]


async def test_zoom_crop_switch(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Zoom/crop is a switch that sends true or false."""
    await _setup(hass, config_entry)
    zoom = _entity_id(hass, "switch", config_entry, "aspect_zoom_crop")
    state = hass.states.get(zoom)
    assert state is not None
    assert state.state == "off"

    await hass.services.async_call("switch", "turn_on", {"entity_id": zoom}, blocking=True)

    assert fake_client.instances[0].sent == [
        ("VARIABLE ASPECT RATIO", {"Variable Aspect Ratio zoom/crop": "true"})
    ]


async def test_number_modes(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """Precise values are typed in; proc amp controls stay sliders."""
    await _setup(hass, config_entry)

    delay = hass.states.get(_entity_id(hass, "number", config_entry, "audio_delay"))
    assert delay is not None
    assert delay.attributes["mode"] == "box"
    assert delay.attributes["min"] == -28
    assert delay.attributes["max"] == 1000

    gain = hass.states.get(_entity_id(hass, "number", config_entry, "proc_amp_gain"))
    assert gain is not None
    assert gain.attributes["mode"] == "slider"


async def test_non_finite_reports_are_ignored(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """inf and nan from the unit make a control unavailable instead of breaking it."""
    fake_client.online = False
    await _setup(hass, config_entry)
    client = fake_client.instances[0]
    client.connected = True
    client.state = {
        "VIDEO PROC AMP": {"Gain": "nan"},
        "VARIABLE ASPECT RATIO": {
            "Variable Aspect Ratio size Y left": "0",
            "Variable Aspect Ratio last output height": "inf",
        },
    }
    client.notify()
    await hass.async_block_till_done()

    gain = hass.states.get(_entity_id(hass, "number", config_entry, "proc_amp_gain"))
    assert gain is not None
    assert gain.state == STATE_UNAVAILABLE

    size_y = hass.states.get(_entity_id(hass, "number", config_entry, "aspect_size_y"))
    assert size_y is not None
    assert size_y.state == STATE_UNAVAILABLE


async def test_unsafe_value_is_a_validation_error(
    hass: HomeAssistant, config_entry: MockConfigEntry, fake_client: type[FakeClient]
) -> None:
    """A value the client refuses to send is reported as invalid input."""
    await _setup(hass, config_entry)
    fake_client.instances[0].send_error = TeranexInvalidValueError("line break")
    gain = _entity_id(hass, "number", config_entry, "proc_amp_gain")

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": gain, "value": 10}, blocking=True
        )

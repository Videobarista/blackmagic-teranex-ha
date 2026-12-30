# Blackmagic Teranex for Home Assistant

⭐ **Using or liking this integration? Give it a star on [GitHub](https://github.com/Videobarista/blackmagic-teranex-ha)**, it helps others find it.

[![Ruff](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/ruff.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/ruff.yml)
[![Hassfest](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hassfest.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hassfest.yml)
[![HACS](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hacs.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hacs.yml)
[![CodeQL](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/codeql.yml)
[![Tests](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/tests.yml)
[![Quality scale: Gold (aligned)](https://img.shields.io/badge/quality%20scale-Gold%20(aligned)-ffd700.svg)](#quality-scale)
[![Local only](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/local-only.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/local-only.yml)
[![IoT class](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FVideobarista%2Fblackmagic-teranex-ha%2Fmain%2Fcustom_components%2Fblackmagic_teranex%2Fmanifest.json&query=%24.iot_class&label=IoT%20class&color=41BDF5)](#local-only)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/Videobarista/blackmagic-teranex-ha)](https://github.com/Videobarista/blackmagic-teranex-ha/releases)

<!-- ha-marketplace:exclude-start -->
[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Videobarista&repository=blackmagic-teranex-ha&category=integration)
<!-- ha-marketplace:exclude-end -->

Home Assistant custom integration for Blackmagic Design Teranex video
processors, using the Teranex Ethernet Protocol on TCP port 9800. Switch
inputs, set the output format and aspect ratio, trim the picture, route audio,
recall and save presets, and see at a glance whether the unit has a signal,
all from Home Assistant, next to whatever else already controls the unit.

## Supported devices

| Model | Status |
| --- | --- |
| Teranex 2D | Developed and tested against a 2D on firmware 5.0, protocol version 1.13. |
| Teranex AV and Teranex 3D | Should work: the Teranex Ethernet Protocol is shared, and settings a model does not have are shown as unknown or unavailable. Not tested. |

Field names are read exactly as the unit reports them, which is not always
what the manual documents. On the tested unit the key is `Output sdi mode`
(lower case) and the SDI input reports as `SDI1`. Keys a model does not
support are absent. The integration never fails on that: a sensor shows such a
value as unknown, and a control stays unavailable (greyed out), so it can never
be set from a guessed starting point.

## Installation

Requires Home Assistant 2026.9 or later.

<!-- ha-marketplace:exclude-start -->
Install with HACS: HACS → Custom repositories → add this repository URL →
category **Integration** → install → restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

Once installed, either accept the Teranex under Settings → Devices & services →
**Discovered** (see [Discovery](#discovery)), or add it by hand: Settings →
Devices & services → Add integration → *Blackmagic Teranex*.

## Configuration

### Setup form

Adding a Teranex by hand asks for two things:

| Field | What to enter |
| --- | --- |
| Host | The IP address of the unit, as shown in Teranex Setup or on the front panel. A host name also works. No `http://` and no path. |
| Port | The control port. Leave it at 9800 unless you changed it on the unit. |

The address is only accepted once the unit answers on it. A discovered unit
needs no form at all: Home Assistant asks one question, *Add Teranex 2D at
192.0.2.30?*, with your unit's name and address.

### Options

Settings → Devices & services → *Blackmagic Teranex* → **Configure**:

| Option | What it does |
| --- | --- |
| Output formats | The formats the *Output format* select offers, comma separated. The Teranex cannot list what it supports, so the integration ships a default set for the 2D. Trim it to what you actually use, writing each format exactly as the unit reports it (`1080p24`, not `1080p23.98`). The format the unit is on is always offered, whatever the list says. |

Saving the options reloads the integration, so the new list takes effect
straight away.

## Discovery

A Teranex announces itself on the network. Once the integration is
installed, Home Assistant finds a unit that is switched on by itself: it
shows up under **Discovered**, and adding it is one question.

A discovered unit is recognised by the hardware ID it announces, not by its
address. When it comes back on a new IP address, for example after a router
restart, Home Assistant updates the address by itself. A unit you added by
hand earlier is picked up the same way the first time it is discovered on
its current address.

Discovery uses mDNS, which does not cross network segments: Home Assistant
and the Teranex need to be on the same network or VLAN, or have an mDNS
reflector between them. If the unit does not show up, add it by hand.

## Changing the IP address

Settings → Devices & services → *Blackmagic Teranex* → three-dot menu on
the entry → **Reconfigure**. Enter the new address; it is only saved once the
unit answers on it, so a typo never breaks a working setup. Entities, history,
dashboards and automations all stay as they are.

The Teranex ships with DHCP enabled. If Home Assistant can discover the unit,
it follows a new address by itself. If not, a DHCP reservation, or a static
address in Teranex Setup, saves you from doing this after every router
restart.

## Supported functions

Around ninety entities. The ones you are least likely to need are disabled by
default; enable them from the device page.

Entity names are prefixed by function — `Proc amp`, `Video adjust`, `Audio`,
`Noise reduction`, `Timecode`, `Captions` — because Home Assistant sorts a
device page alphabetically. Set-and-forget settings sit under Configuration
rather than Controls, so what is left in Controls is what you touch during a
show. Names are translated (English and Dutch).

### Video

| Entity | Type |
| --- | --- |
| Video input, Audio source | select |
| Output format, Output aspect ratio, Output analogue | select |
| Output aspect size, position and trim, X and Y | number |
| Output aspect zoom/crop | switch |
| Proc amp gain, black level, saturation, hue, sharpness, R-Y, B-Y | number |
| Proc amp red, green and blue trim | number |
| Video adjust luma and chroma clipping | number |
| Video adjust fill luma, Cb and Cr | number |
| Video input auto detection, wide SD source | switch |

The *Output aspect* size, position and trim controls are the ADJ menu from the
front panel: fine-tuning on top of the chosen aspect ratio. Horizontal values
are in pixels and vertical values in lines of the current output format, so
their range follows the output: about ±1920 on an HD output and ±3840 on UHD.
Trim is limited to half the picture. Until the unit has reported its output
size, these controls stay unavailable rather than guess a range. The protocol
has separate left and right fields for 3D on the Teranex 3D; only the left
fields do anything on a 2D, so those are the ones exposed.

### Noise reduction

| Entity | Type |
| --- | --- |
| Noise reduction | switch |
| Noise reduction bias | number |
| Split screen, Red overlay | switch |

### Test pattern

| Entity | Type |
| --- | --- |
| Test pattern | select |
| Test pattern on signal loss | select |

### Audio

| Entity | Type |
| --- | --- |
| Audio output 1 to 16 | select |
| Audio input level | number (dB) |
| Audio delay | number (ms) |

Output channel 1 is `AudioOut0` in the protocol, so *Audio output 1* writes
`AudioOut0`. Sources are the 16 embedded inputs, the 8 Dolby decoded
channels and the built-in test tones. Only the first two output channels are
enabled by default. Input level is shown in decibels; the unit stores tenths
of a decibel, and the integration converts in both directions.

### Timecode and captions

| Entity | Type |
| --- | --- |
| Timecode mode, start source, drop frame | select |
| Timecode start value, jam sync value | text |
| Timecode input and output line | number |
| Captions insert | switch |
| Captions input and output line | number |
| AFD insert, AFD output line | select, number |

### Status and diagnostics

| Entity | Type |
| --- | --- |
| Connection | binary sensor, stays available while the unit is off |
| Input signal, Genlock locked, Timecode present, Captions present | binary sensor |
| Still frame, Optical module | binary sensor |
| Input format, Input pixel format | sensor |
| Model, Software version, FPGA version, Protocol version, Friendly name, IP address | sensor |

### Presets and the save_preset action

Recalling a preset is the *Preset* select. Saving is the action
`blackmagic_teranex.save_preset`, deliberately not a button: it overwrites
every setting in that preset slot and cannot be undone.

```yaml
action: blackmagic_teranex.save_preset
target:
  entity_id: select.teranex_2d_preset
data:
  preset: 3
```

Targeting the whole device also works; only the Preset entity acts on it.

Only Home Assistant administrators can run `save_preset`; for any other user
it is refused (see [Security](#security)). Automations can always use it,
because they do not run as a signed-in user.

## How data is updated

The Teranex sends a full state dump on connect and then pushes every change,
whoever made it — front panel, Teranex Setup or another controller. The
integration holds one persistent connection and never polls, so Home
Assistant stays in sync within a fraction of a second, also while other
software drives the unit at the same time. A short keepalive every 30 seconds
notices a connection that died silently.

- A command's ACK means "understood", not "applied". The integration never
  writes optimistically; an entity only changes when the unit reports the new
  value.
- Status updates carry only the fields that changed, so they are merged into
  the known state rather than replacing a whole block.
- Every command is built only from the setting and the value you choose,
  never from a default. A control stays unavailable until the unit has
  reported its current value, so there is nothing to start from that the unit
  did not say itself.

### When the unit is switched off

A Teranex in a rack is often powered by a switched outlet, so being off is a
normal state rather than a fault:

- Setup never fails on an unreachable unit. The device and its entities are
  there and show as unavailable.
- The **Connection** sensor stays available and reads *Disconnected*, so the
  device page explains itself.
- The device keeps its name, model and firmware version while off, as the
  unit last reported them.
- The integration keeps reconnecting in the background, starting at 5 seconds
  and backing off to once a minute, and picks the unit up as soon as it
  answers.
- The log gets one line when the unit goes offline and one when it comes
  back, not a line per retry.

## Use cases

- **One-button show start.** A dashboard button or a schedule recalls the
  show preset, picks the right input and sets the output format, so nobody
  has to walk to the rack.
- **Signal alarms.** Get a notification on your phone when the input signal
  drops during a show, or when genlock is lost.
- **Line-up and rehearsal.** Put bars on the output while the screen and
  projector are set up, and back to the live input when the doors open.
- **Lip-sync per venue.** Store the audio delay that suits a room and set it
  from a scene, instead of fiddling with the front panel.
- **A rack you can see.** Show input format, signal and connection on the same
  dashboard as the rest of the AV equipment.

## Examples

### Show preset when the doors open

```yaml
alias: "Teranex: show preset at doors open"
triggers:
  - trigger: time
    at: "19:30:00"
conditions:
  - condition: state
    entity_id: binary_sensor.teranex_2d_connection
    state: "on"
actions:
  - action: select.select_option
    target:
      entity_id: select.teranex_2d_preset
    data:
      option: "Preset 2"
```

### Notify when the input signal drops

```yaml
alias: "Teranex: input signal lost"
triggers:
  - trigger: state
    entity_id: binary_sensor.teranex_2d_input_signal
    from: "on"
    to: "off"
    for: "00:00:05"
actions:
  - action: notify.notify
    data:
      message: "The Teranex lost its input signal."
```

A unit that is switched off becomes *unavailable*, not *off*, so this does
not fire when the rack is powered down.

### Bars for line-up, live input for the show

```yaml
alias: "Teranex: line-up bars"
sequence:
  - action: select.select_option
    target:
      entity_id: select.teranex_2d_test_pattern
    data:
      option: "Bars"
  - delay: "00:10:00"
  - action: select.select_option
    target:
      entity_id: select.teranex_2d_test_pattern
    data:
      option: "None"
```

### Audio delay for this room

```yaml
action: number.set_value
target:
  entity_id: number.teranex_2d_audio_delay
data:
  value: 40
```

Entity IDs depend on the name of your unit; use the ones on your device page.

## Known limitations

- **No power control.** The Teranex has no power on, standby or Wake-on-LAN
  command, so there is no power entity. Use the **Connection** sensor to see
  whether the unit is up.
- **Active preset unknown.** The unit never reports which preset is active.
  The Preset entity shows the last preset recalled from Home Assistant and
  goes back to unknown when anyone recalls one from the front panel.
- **No test tone on a 2D.** The protocol documents the test tone for the
  Teranex AV only. A 2D accepts the command but ignores it, so there is no
  entity for it.
- **Panel lock and remote lock are not exposed.** They can be written over the
  protocol but are never reported back, so an entity would only ever guess.
- **The format list is not read from the unit.** The protocol cannot list the
  formats a model supports; see [Options](#options).
- **No authentication or encryption.** That is the protocol, not the
  integration; see [Security](#security).
- **Discovery needs the same network segment.** See [Discovery](#discovery).

## Troubleshooting

**The entities are unavailable.** The unit is off or cannot be reached. Check
the **Connection** sensor, then that the unit answers on its address: in Teranex
Setup, or with `nc <address> 9800` from another computer, which should print a
block of status lines. If the address changed, use
[Reconfigure](#changing-the-ip-address).

**The unit does not show up under Discovered.** Home Assistant and the Teranex
are probably on different network segments; add it by hand. You can check what
Home Assistant sees under Settings → System → Network → Zeroconf browser.

**A setting gives an error and the entity does not move.** The unit answered
the command with NACK. That usually means your model spells the value
differently. Turn on debug logging (below) to see what the unit actually sends.

**An entity stays unknown, or a control stays unavailable while the unit is
on.** Your model does not report that setting. That is normal for settings
other models have and yours does not. Controls only become available once the
unit has reported their value.

**See the protocol traffic.** Add this to `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.blackmagic_teranex: debug
```

**Share what your unit reports.** Device page → three-dot menu → **Download
diagnostics**. The file contains everything the unit last reported, with its
address, hardware ID and network settings removed, so it is safe to attach to
an issue.

## Security

The Teranex protocol has no authentication or encryption, so anyone who can
reach port 9800 can change the unit. Keep it on a separate network segment
that only Home Assistant and your own control software can reach.

The integration adds its own safeguards: every value is checked before it is
sent, everything the unit sends is length- and count-limited, and malformed
replies lead to a clean reconnect. The `save_preset` action, which overwrites
a preset slot on the unit, can only be run by Home Assistant administrators;
other users get an "unauthorized" error. Automations can still use it.
Details and a recommended firewall setup are in [SECURITY.md](SECURITY.md).

## Local only

The integration only talks to your Teranex, never to the internet or any
other service. Two automated checks back the **Local only** badge:

- `scripts/check_local_only.py` (the badge's workflow, standard library only)
  reads the manifest and the code: `local_push` IoT class, no dependencies or
  extra Python packages, no discovery except the one Teranex announcement,
  no listeners, UDP or HTTP of any kind, no other processes or code loaded
  at run time, and no hard-coded addresses. The only connection in the code
  is one TCP stream in `protocol.py`, and it may only go to the host and port
  from your configuration.
- The tests run the real protocol client against a fake Teranex and record
  every TCP connection during the config flow, discovery, setup, keepalive,
  commands, a reconnect and a reconfigure, and check that all of them go to
  the host and port you entered or the unit announced. Real network access
  is blocked in the tests, so anything else would fail.

Discovery is done by Home Assistant itself, which listens for mDNS
announcements on your local network. The integration only accepts the
announcement of a Teranex (`_blackmagic._tcp` with class Teranex) and
contacts the unit only after you confirm.

The **IoT class** badge shows the class declared in the manifest
(`local_push`: the unit pushes every change over the local network).

If you enter a host name instead of an IP address, your system looks it up
through its normal DNS settings. This covers the integration itself; what
Home Assistant does (for example its optional analytics) is up to your Home
Assistant settings.

## Brand images

The integration ships its own icon in `custom_components/blackmagic_teranex/brand/`,
which Home Assistant 2026.3 and later picks up automatically. It is an original,
generic design — a 4:3 picture becoming a 16:9 picture — and not the
Blackmagic Design logo. Replace `icon.png` (256x256) and `icon@2x.png`
(512x512) with your own artwork if you prefer, then restart Home Assistant.

## Removal

Settings → Devices & services → *Blackmagic Teranex* → three-dot menu on
the entry → **Delete**. To remove the code as well, uninstall the repository
in HACS and restart Home Assistant. Nothing is changed on the Teranex itself.

## Quality scale

**Quality scale: Gold (aligned).** The integration follows the Bronze, Silver and Gold rules of the Home Assistant integration quality scale. Home Assistant
only grades core integrations, so this is a self-assessment, not an official
tier, recorded rule by rule in
[`quality_scale.yaml`](custom_components/blackmagic_teranex/quality_scale.yaml).

Rules that do not apply are marked exempt there, each with the reason:

- *test-before-setup*: setup deliberately never fails on a switched-off unit;
  the connection is tested in the config flow and in reconfigure instead.
- *reauthentication-flow*: the protocol has no password.
- *dynamic-devices* and *stale-devices*: one entry is one Teranex.
- *repair-issues*: there is nothing for a user to repair. A unit that is off
  is normal and shown by the Connection sensor, and a new address is followed
  through discovery or changed with Reconfigure.

The Tests workflow fails below 95 % line coverage. The suite covers the config
flow, discovery, reconfigure, the options flow, setup with the unit on and off,
every platform, the save_preset action and that only administrators can run
it, controls staying unavailable until the unit reports them, translated
errors, diagnostics, the protocol client and that all traffic stays on the
configured unit.

## License

MIT — see [LICENSE](LICENSE).

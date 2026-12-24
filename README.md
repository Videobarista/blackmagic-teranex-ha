# Blackmagic Teranex for Home Assistant

[![Ruff](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/ruff.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/ruff.yml)
[![Hassfest](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hassfest.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hassfest.yml)
[![HACS](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hacs.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/hacs.yml)
[![CodeQL](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/codeql.yml)
[![Tests](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/tests.yml)
[![Quality scale: Bronze](https://img.shields.io/badge/quality%20scale-Bronze%20aligned-cd7f32.svg)](#quality-scale)
[![Local only](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/local-only.yml/badge.svg?branch=main)](https://github.com/Videobarista/blackmagic-teranex-ha/actions/workflows/local-only.yml)
[![IoT class](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FVideobarista%2Fblackmagic-teranex-ha%2Fmain%2Fcustom_components%2Fblackmagic_teranex%2Fmanifest.json&query=%24.iot_class&label=IoT%20class&color=41BDF5)](#local-only)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/Videobarista/blackmagic-teranex-ha)](https://github.com/Videobarista/blackmagic-teranex-ha/releases)

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Videobarista&repository=blackmagic-teranex-ha&category=integration)

Home Assistant custom integration for Blackmagic Design Teranex video
processors, using the Teranex Ethernet Protocol on TCP port 9800.

Developed against a **Teranex 2D**.

## Status

Stable, running against a Teranex 2D.

## When the unit is switched off

A Teranex in a rack is often powered by a switched outlet, so being off is a
normal state rather than a fault. The integration treats it that way:

- Setup never fails on an unreachable unit. Home Assistant starts, the device
  and its entities are there, and they show as unavailable.
- The **Connection** sensor stays available and reads *Disconnected*, so the
  device page explains itself.
- The device keeps its name, model and firmware version while off. They are
  remembered from the last time the unit answered.
- The integration keeps reconnecting in the background, starting at 5
  seconds and backing off to once a minute, and picks the unit up as soon as
  it answers.
- The log gets one line when the unit goes offline and one when it comes back,
  not a line per retry.

## Why local push

The Teranex sends a full state dump on connect and then pushes every change,
whoever made it — front panel, Teranex Setup, or another controller. The
integration holds one persistent connection and never polls, so Home Assistant
stays in sync even when the unit is driven by other software at the same time.

Two consequences of that design, both deliberate:

- A command's ACK means "understood", not "applied". The integration never
  writes optimistically; entity state changes only when the device reports it.
- Status updates carry only the fields that changed, so they are merged into
  the known state rather than replacing a whole block.

## Installation

HACS → Custom repositories → add this repository URL → category
**Integration** → install → restart Home Assistant → Settings → Devices &
services → Add integration → *Blackmagic Teranex*.

Enter the IP address of the unit. Port 9800 is the default.

## Discovery

A Teranex announces itself on the network. Once the integration is
installed, Home Assistant finds a unit that is switched on by itself: it
shows up under Settings → Devices & services → **Discovered**, and adding it
is one question, *Teranex 2D at 192.0.2.30?* (with your unit's name and
address). Adding a unit by hand keeps working as before.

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

The Teranex ships with DHCP enabled. If Home Assistant can discover the unit
(see [Discovery](#discovery)), it follows a new address by itself. If not,
a DHCP reservation, or a static address in Teranex Setup, saves you from
doing this after every router restart.

## Entities

Around ninety entities. The ones you are least likely to need are disabled by
default; enable them from the device page.

Entity names are prefixed by function — `Proc amp`, `Video adjust`, `Audio`,
`Noise reduction`, `Timecode`, `Captions` — because Home Assistant sorts a
device page alphabetically. Set-and-forget settings sit under Configuration
rather than Controls, so what is left in Controls is what you touch during a
show.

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
| Audio input level | number |
| Audio delay | number |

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
| Input signal, Genlock locked, Timecode, Closed captions | binary sensor |
| Still frame, Optical module | binary sensor |
| Input format, Input pixel format | sensor |
| Model, Software version, FPGA version, Protocol version, Friendly name, IP address | sensor |
| Preset | select |

## Saving presets

Recalling a preset is a normal select. Saving is the action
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

The device never reports which preset is active, so the Preset entity shows
the last preset recalled from Home Assistant and goes back to unknown when
anyone recalls one from the front panel.

## Test tone

Not implemented. The protocol documents the test tone for the Teranex AV only.
A 2D reports the field and accepts the command, but ignores it and reports
`None` straight back, so an entity for it would only ever look broken.

## Aspect adjustment

The *Output aspect* size, position and trim controls are the ADJ menu from the
front panel: fine-tuning on top of the chosen aspect ratio. Horizontal values
are in pixels and vertical values in lines of the current output format, so
their range follows the output: about ±1920 on an HD output and ±3840 on
UHD. Trim is limited to half the picture. Until the unit has reported its
output size, the ranges assume HD.

The protocol has separate left and right fields for 3D on the Teranex 3D. On
a 2D only the left fields do anything, so those are the ones exposed.

## Audio routing

Output channel 1 is `AudioOut0` in the protocol, so the entity named *Audio
output 1* writes `AudioOut0`. Sources are the 16 embedded inputs, the 8 Dolby
decoded channels, and the built-in test tones. Only the first two output
channels are enabled by default; enable the rest from the device page.

Input level is shown in decibels. The device stores it in tenths of a decibel,
which the integration converts in both directions.

## Output formats

The Teranex cannot list the formats it supports, so the integration ships a
default set for the 2D. Trim it to what you actually use through the
integration options, writing each format exactly as the device reports it
(`1080p24`, not `1080p23.98`). The format currently active on the device is
always offered, whatever the list says.

If the device answers a setting with NACK, Home Assistant shows an error and
the entity does not move. That usually means your model spells the value
differently; turn on debug logging to see what it actually sends.

## Power state

The Teranex has no power on, standby or Wake-on-LAN command, so there is no
power entity. Use the **Connection** sensor to see whether the unit is up; see
[When the unit is switched off](#when-the-unit-is-switched-off).

`Panel lock` and `Remote lock` can be written over the protocol but are never
reported back by the device, so they are not exposed as entities.

## Notes on field names

Field names are read exactly as the device reports them, which is not always
what the manual documents. On the tested unit the key is `Output sdi mode`
(lower case) and the SDI input reports as `SDI1`. Keys that a model does not
support are simply absent, and the integration treats absent as unknown rather
than failing.

## Troubleshooting

Add this to `configuration.yaml` to see the protocol traffic:

```yaml
logger:
  logs:
    custom_components.blackmagic_teranex: debug
```

A switched-off processor is a normal condition in a rack, so it logs one info
line when it goes offline and one when it comes back. The individual reconnect
attempts in between only show at debug level.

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

Aligned with the Home Assistant quality scale: Bronze. Home Assistant only
grades core integrations, so this is a self-assessment, recorded rule by rule
in [`quality_scale.yaml`](custom_components/blackmagic_teranex/quality_scale.yaml).

One Bronze rule is deliberately exempt: *test-before-setup*. That rule wants
setup to fail when the device cannot be reached, which would turn every
switched-off Teranex into a "Failed to set up" error. The connection is tested
in the config flow and in reconfigure instead.

The test suite covers the config flow, discovery, reconfigure, the options
flow, setup with the unit on and off, the save_preset action, the protocol
parser, and that all traffic stays on the configured unit.

## Security

The Teranex protocol has no authentication or encryption, so anyone who can
reach port 9800 can change the unit. Keep it on a separate network segment
that only Home Assistant and your own control software can reach.

The integration adds its own safeguards: every value is checked before it is
sent, everything the unit sends is length- and count-limited, and malformed
replies lead to a clean reconnect. Details and a recommended firewall setup
are in [SECURITY.md](SECURITY.md).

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

[Discovery](#discovery) is done by Home Assistant itself, which listens for
mDNS announcements on your local network. The integration only accepts the
announcement of a Teranex (`_blackmagic._tcp` with class Teranex) and
contacts the unit only after you confirm.

The **IoT class** badge shows the class declared in the manifest
(`local_push`: the unit pushes every change over the local network).

If you enter a host name instead of an IP address, your system looks it up
through its normal DNS settings. This covers the integration itself; what
Home Assistant does (for example its optional analytics) is up to your Home
Assistant settings.

## License

MIT — see [LICENSE](LICENSE).

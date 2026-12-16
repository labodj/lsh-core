# Labo Smart Home · Core

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/labodj/lsh-core/main/assets/lsh-core-dark.webp">
  <img align="right" width="100" height="100" alt="" src="https://raw.githubusercontent.com/labodj/lsh-core/main/assets/lsh-core.webp">
</picture>

[![PlatformIO Registry](https://badges.registry.platformio.org/packages/labodj/library/lsh-core.svg)](https://registry.platformio.org/libraries/labodj/lsh-core)
[![CI](https://github.com/labodj/lsh-core/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/labodj/lsh-core/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/labodj/lsh-core?display_name=tag&sort=semver)](https://github.com/labodj/lsh-core/releases/latest)

**[Build one light](#first-build)** ·
[Use the optional wizard](https://github.com/labodj/labo-smart-home#quick-start) ·
[Edit the wiring](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md)

A button can switch a relay on the controller alone. The local loop also works when the
network is down. `lsh-core` turns a small TOML file into a static controller profile at
build time.

**Changing a switch?** In `lsh_devices.toml`, find the button by name or pin. For a
simple toggle, edit `short` to point to a different actuator key and build the same
controller. Keep `lsh_devices.lock.toml` alongside your configuration.

## What lsh-core Owns

`lsh-core` is intentionally close to the physical panel:

- it reads wired inputs
- it drives relays and indicators
- it keeps local behavior usable when the network is unavailable
- it emits controller topology and state to the bridge
- it applies local fallback when a network-assisted click cannot complete

The bridge, MQTT broker and coordinator add visibility and distributed behavior. The
physical panel does not depend on those layers for its local loop.

## What You Need

Use PlatformIO with Python 3.11 or newer and an Arduino-compatible AVR target. The first
example uses a Controllino Maxi. Match the pin labels to your own board. Compiling is
possible without hardware. The first build needs internet access to install the pinned
packages.

The ESP32 Bridge is optional. Add it for MQTT/Homie. To coordinate multiple controllers,
run LSH Logic in Node-RED or the standalone Coordinator.

## First Build

Copy the
[one-button folder](https://github.com/labodj/lsh-core/tree/main/examples/one-button) to
your project directory. Open that copy in PlatformIO and select **Build**. From a source
checkout, the equivalent command is

```bash
platformio run -d examples/one-button
```

Look for `.pio/build/kitchen_release/firmware.hex` inside the example. The button on A0
targets R0. Change `short = "ceiling"` to `short = "desk"` under
`[devices.kitchen.buttons.door]` and build again to target R1. The controller keeps its
Bridge serial port available. Upload is a separate step.

For multiple controllers, see the
[two-controller project](https://github.com/labodj/lsh-core/tree/main/examples/multi-device-project).
Run `platformio run -d examples/multi-device-project -e J1_release` from the checkout.
`J2_release` adds a network click with local fallback.

[Reopen an existing project](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md#reopen-a-project)
to edit the same file and keep its IDs.

## Create a Consumer Project

The copied folder above is already a standalone project. For a guided start, download
the launcher from the
[LSH Quick Start](https://github.com/labodj/labo-smart-home#quick-start). In the
directory containing `lsh-stack.pyz`, run:

```bash
python lsh-stack.pyz new my-lsh-core
cd my-lsh-core
python lsh-stack.pyz setup
python lsh-stack.pyz core list
```

Keep `lsh_devices.lock.toml` alongside the topology. You can stop after the local test.
The Bridge UART remains reserved. To expand the same project later, preview
`python lsh-stack.pyz bridge add --dry-run`, run `python lsh-stack.pyz bridge add` and
repeat `setup`.

The new project uses the PlatformIO Registry. Edit its `lsh_devices.toml` to match your
wiring and rebuild. The output is `.pio/build/core_panel/firmware.hex`. For an existing
PlatformIO project, follow the
[manual setup](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md#quick-start)
to install the library and configure its pre-build hook.

## Configuration Model

User-authored configuration lives in TOML:

```toml
schema_version = 2
preset = "controllino-maxi/fast-msgpack"

[controller]
debug_serial = "Serial"
bridge_serial = "Serial2"

[devices.kitchen]
name = "kitchen"

[devices.kitchen.actuators.ceiling]
pin = "R0"
auto_off = "30m"

[devices.kitchen.buttons.door]
pin = "A0"
short = "ceiling"
long = { after = "900ms", action = "off", targets = "ceiling" }
super_long = { after = "2s", action = "all_off" }

[devices.kitchen.indicators.ceiling_led]
pin = "D0"
when = "ceiling"
```

Generated headers are an implementation detail. Edit `lsh_devices.toml`, regenerate and
build. When IDs are auto-assigned, commit `lsh_devices.lock.toml` beside the TOML
profile so public bridge-facing IDs stay stable over time.

Read
[docs/static-toml-config.md](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md)
for the schema reference and
[docs/cookbook.md](https://github.com/labodj/lsh-core/blob/main/docs/cookbook.md) for
copyable patterns.

## Board Support

Controllino is the hardware path documented in most detail, but it is not required. The
public compatibility matrix also keeps generic Arduino AVR targets in CI.

| Board / family          | PlatformIO board   | Example environment                      | Recommended profile                 |
| ----------------------- | ------------------ | ---------------------------------------- | ----------------------------------- |
| Controllino Maxi        | `controllino_maxi` | `multi-device-project:J1_release`        | `controllino-maxi/fast-msgpack`     |
| Arduino Mega 2560       | `megaatmega2560`   | `avr-board-matrix:mega2560_fast_release` | `arduino-generic/json` or `msgpack` |
| Arduino Uno             | `uno`              | `avr-board-matrix:uno_release`           | `arduino-generic/json`              |
| Arduino Nano ATmega328P | `nanoatmega328`    | `avr-board-matrix:nano_release`          | `arduino-generic/json`              |

For a new board, start with `preset = "arduino-generic/json"`, numeric Arduino pins and
`fast_io = false`. Enable faster codecs or direct-port I/O only after a release build
and static analysis are clean.

## Hardware Integration

The public Controllino path assumes a straightforward field model:

- wall buttons connect controller input pins to the controller supply voltage
- indicator outputs normally drive low-voltage LEDs or illuminated button panels
- relay outputs switch the attached loads within the limits of the board and
  installation
- the controller-to-bridge link uses a hardware serial port

On Controllino Maxi, the bridge link usually uses `Serial2`. A Controllino uses 5 V
logic while an ESP32 uses 3.3 V logic, so the serial path needs a proper logic level
shifter between controller `TX/RX` and ESP32 `RX/TX`.

For the full panel-level layout, power topology and serviceability notes, read the
[Labo Smart Home hardware overview](https://github.com/labodj/labo-smart-home/blob/main/HARDWARE_OVERVIEW.md).

## Runtime Shape

```text
+------------+    serial    +------------+    MQTT    +--------------+
| lsh-core   | <----------> | lsh-bridge | <--------> | coordinator  |
| controller |              | ESP32      |            | or Node-RED  |
+------------+              +------------+            +--------------+
```

Important invariants:

- topology is static between controller boots
- generated resource counts define the exact actuator/button/indicator capacity
- `lsh-core` sends `BOOT` after configuration so the bridge can resync details and state
- JSON serial uses newline-delimited frames
- MsgPack serial uses delimiter-and-escape framing
- the protocol assumes a trusted environment

For the full public runtime profile, read the
[LSH reference stack](https://github.com/labodj/labo-smart-home/blob/main/REFERENCE_STACK.md).

## Network Clicks and Fallback

Long and super-long clicks can ask the coordinator to perform distributed work. If the
network path does not complete in time, `lsh-core` applies the configured fallback.

```toml
long = { network = true, fallback = "local", targets = ["ceiling"], action = "on" }
super_long = { network = true, fallback = "do_nothing" }
```

Use `fallback = "local"` when the button needs to act on the local controller too. Use
`fallback = "do_nothing"` for actions that only make sense when the distributed runtime
is available.

## Documentation

- [DOCS.md](https://github.com/labodj/lsh-core/blob/main/DOCS.md): repository
  documentation map
- [docs/static-toml-config.md](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md):
  schema v2 reference
- [docs/cookbook.md](https://github.com/labodj/lsh-core/blob/main/docs/cookbook.md):
  configuration recipes
- [docs/feature-flags.md](https://github.com/labodj/lsh-core/blob/main/docs/feature-flags.md):
  compile-time tuning knobs
- [Doxygen API reference](https://labodj.github.io/lsh-core/): class and method
  documentation for the latest tagged release

The hosted API reference tracks the latest tagged release. The `main` branch may
describe newer work that has not been tagged yet.

## Building and Uploading

From a starter created with `new my-lsh-core --core`, run `platformio run -e core_panel`
to build. For another name, find the environment with `python lsh-stack.pyz core list`.
When your wiring matches the profile and you have identified the target board, select
its serial port for the upload:

```bash
platformio device list
```

Replace `YOUR_PORT` with that board's port. Run this only when ready to replace the
firmware.

```bash
platformio run -e core_panel --target upload --upload-port YOUR_PORT
```

In a full-stack installation, use the device-specific instructions in
`generated/README.generated.md`.

From a checkout of this repository, use the example paths shown in
[First Build](https://github.com/labodj/lsh-core#first-build).

## PlatformIO Registry Releases

Maintainers publish the library as a PlatformIO package only after the package smoke
test has passed. That test packs the current checkout, verifies that the TOML generator
and schema are present, rejects local cache/build directories and builds a temporary
consumer project from the packed archive. A manual **CI & Release** run performs the
checks even on a tag. Only pushing a version tag starts publication in this workflow.

Manual release commands:

```bash
platformio pkg pack
platformio account login
platformio pkg publish --owner labodj --type library --no-interactive
```

After a Registry release, consumers can select compatible Registry releases:

```ini
lib_deps = labodj/lsh-core @ ^5.0.0
```

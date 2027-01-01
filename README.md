<h1 align="center">
  <img width="96" height="96" alt=""
    src="https://raw.githubusercontent.com/labodj/lsh-core/main/assets/lsh-core.svg"><br>
  Labo Smart Home Core
</h1>

<p align="center">
  <a href="https://registry.platformio.org/libraries/labodj/lsh-core"><img
    alt="PlatformIO Registry" src="https://badges.registry.platformio.org/packages/labodj/library/lsh-core.svg"></a>
  <a href="https://github.com/labodj/lsh-core/actions/workflows/ci.yml"><img
    alt="CI" src="https://github.com/labodj/lsh-core/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/labodj/lsh-core/releases/latest"><img
    alt="Latest Release" src="https://img.shields.io/github/v/release/labodj/lsh-core?display_name=tag&amp;sort=semver"></a>
</p>

**Control your lights without a network or server.** The Core runs on a wired
controller. It reads a wall button and switches a relay right there in the panel.

In [Labo Smart Home](https://github.com/labodj/labo-smart-home), you choose which light
a button controls in a text file called `lsh_devices.toml`. You can also switch several
lights with one press or turn a light off after a set time.

**[Build the example](#first-build)** ·
[Use the setup wizard](https://github.com/labodj/labo-smart-home#quick-start) ·
[Edit a project](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md#reopen-a-project)

## What You Need

Install [PlatformIO](https://platformio.org/install) to build the firmware and
[Python 3.11 or newer](https://www.python.org/downloads/) to read the configuration. The
first build downloads the libraries. You can try it before connecting a board.

The example targets a Controllino Maxi. For another Arduino-compatible AVR board, check
[board support](#board-support) and match the pins to your wiring.

## First Build

Download the project for your board from the table below. Extract the matching ZIP and
open the folder containing `platformio.ini` in PlatformIO. Select **Build** or run the
following command there.

```bash
platformio run
```

| Controller                | Project                                                                                                    | Output folder under `.pio/build/` |
| ------------------------- | ---------------------------------------------------------------------------------------------------------- | --------------------------------- |
| Controllino Maxi          | [lsh-core-maxi.zip](https://github.com/labodj/lsh-core/releases/latest/download/lsh-core-maxi.zip)         | `kitchen_release`                 |
| Arduino Mega 2560         | [lsh-core-mega2560.zip](https://github.com/labodj/lsh-core/releases/latest/download/lsh-core-mega2560.zip) | `mega2560_fast_release`           |
| Arduino Uno               | [lsh-core-uno.zip](https://github.com/labodj/lsh-core/releases/latest/download/lsh-core-uno.zip)           | `uno_release`                     |
| Arduino Nano (ATmega328P) | [lsh-core-nano.zip](https://github.com/labodj/lsh-core/releases/latest/download/lsh-core-nano.zip)         | `nano_release`                    |

Look for `firmware.hex`. Uploading the program is a
[separate step](#building-and-uploading). Each project builds independently.

**Try a local edit on the Maxi.** Open `lsh_devices.toml`, find
`[devices.kitchen.buttons.door]` and change `short = "ceiling"` to `short = "desk"`.
Build again. The same button on A0 now targets relay R1 instead of R0. Keep
`lsh_devices.lock.toml` with your configuration so the IDs stay the same.

From a source checkout, run `platformio run -d examples/one-button` for the
[Maxi example](https://github.com/labodj/lsh-core/tree/main/examples/one-button). For
multiple controllers, see the
[two-controller project](https://github.com/labodj/lsh-core/tree/main/examples/multi-device-project).
Run `platformio run -d examples/multi-device-project -e J1_release` from the checkout.
`J2_release` adds a network click with local fallback.

## Start with the Wizard

The example above is a complete project. To create one from scratch, download the setup
tool from the [LSH Quick Start](https://github.com/labodj/labo-smart-home#quick-start).
Keep the defaults for this walkthrough. On Windows use `py -3` in place of `python3`.
You can compile now or return to the saved launcher later.

```bash
python3 lsh-stack.pyz new my-lsh-core
cd my-lsh-core
python3 lsh-stack.pyz
python3 lsh-stack.pyz explain panel
```

Check the current button, input pin, action, relay and output pin. For the defaults,
after a separate USB upload, a short press of `wall_button` on A0 should toggle `light`
on R0. If you changed a hold action, check `explain` for the press or release timing.
You can stop after this local test. The controller keeps a serial port ready for an
optional [ESP32 Bridge](https://github.com/labodj/lsh-bridge), which connects it to the
network. To expand the same project later, preview
`python3 lsh-stack.pyz bridge add --dry-run`, run `python3 lsh-stack.pyz bridge add` and
repeat `setup`.

The new project uses the PlatformIO Registry. Edit its `lsh_devices.toml` to match your
wiring and rebuild. The output is `.pio/build/core_panel/firmware.hex`. For an existing
PlatformIO project, follow the
[manual setup](https://github.com/labodj/lsh-core/blob/main/docs/static-toml-config.md#quick-start)
to install the library and configure its pre-build hook.

## Configuration Model

User-authored configuration lives in TOML:

```toml
schema_version = 3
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

## How it works

A button press reaches the Core over a wire. The Core evaluates the action and switches
the relay. The optional Bridge lets other applications follow those changes.

<picture>
  <source media="(max-width: 640px)" srcset="https://raw.githubusercontent.com/labodj/labo-smart-home/main/assets/how-it-works-mobile.svg">
  <img src="https://raw.githubusercontent.com/labodj/labo-smart-home/main/assets/how-it-works.svg"
    alt="The Core switches a light locally. The optional Bridge adds MQTT.">
</picture>

### Controller behavior

- topology is static between controller boots
- generated resource counts define the exact actuator/button/indicator capacity
- `lsh-core` sends `BOOT` after configuration so the bridge can resync details and state
- JSON serial uses newline-delimited frames
- MsgPack serial uses delimiter-and-escape framing
- the protocol assumes a trusted environment

For the full public runtime profile, read the
[LSH reference stack](https://github.com/labodj/labo-smart-home/blob/main/REFERENCE_STACK.md).

## Network Clicks and Fallback

A long or super-long press can ask a coordinator to control another room. If the Core
receives no acknowledgement in time, it runs the configured fallback. Once the
coordinator acknowledges the request, the Core retries sending the confirmation if
needed and skips the local fallback to avoid acting twice.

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
  device settings reference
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
to build. For another name, find the environment with `python3 lsh-stack.pyz core list`.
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

## Verify a download

For an immutable [release](https://github.com/labodj/lsh-core/releases), follow **Verify
the download** in its notes before using the file. The commands check each starter ZIP
and the attached library archive against the tag, public commit and release workflow.
Set `file` to the download you selected.

## PlatformIO Registry Releases

Maintainers publish the library as a PlatformIO package only after the package smoke
test has passed. That test packs the current checkout, verifies that the TOML generator
and schema are present, rejects local cache/build directories and builds a temporary
consumer project from the packed archive. A manual **CI & Release** run performs the
checks even on a tag. Only pushing a version tag starts publication in this workflow.
Push the version commit to `main` first and wait for CI to pass. The tag job sends the
tested archive to PlatformIO and compares all files from a fresh installation before
publishing the ZIPs and library together. Retry the failed job with the original build
artifacts if indexing takes longer than expected.

After a Registry release, consumers can select compatible Registry releases:

```ini
lib_deps = labodj/lsh-core @ ^7.0.1
```

# Static TOML Configuration

`lsh-core` uses TOML as the public device configuration format. A user describes
controllers, relays, buttons, indicators and click behavior in one declarative file; the
generator validates it and emits optimized C++ for the selected firmware profile.

Generated headers are an implementation detail. Edit `lsh_devices.toml`, regenerate, and
build. Commit `lsh_devices.lock.toml` with the TOML profile whenever IDs are
auto-assigned, because it preserves the public wire IDs across future edits.

## Mental Model

A profile has two layers:

- public input: `lsh_devices.toml`
- generated output: C++ headers under the configured include directory

The public schema is written for humans: resources are named TOML tables, buttons
reference actuators by name, Controllino presets accept short pin names such as `R0` and
`A0`, and common behavior uses semantic fields instead of raw preprocessor defines.

The generated C++ is intentionally machine-oriented: it contains dense indexes,
specialized switch/range lookups, static payload bytes, direct click action bodies and
exact resource counts tailored to one device. This split keeps the configuration easy to
read while still giving AVR firmware a compile-time topology.

## Quick Start

Start in an empty project directory. Create `platformio.ini` with this environment:

```ini
[env:kitchen_release]
platform = atmelavr
framework = arduino
board = controllino_maxi
lib_deps =
    labodj/lsh-core @ ^4.0.7
    controllino-plc/CONTROLLINO
build_unflags = -std=gnu++11 -std=c++11
build_flags =
    -I include
    -std=gnu++17
extra_scripts = pre:.pio/libdeps/kitchen_release/lsh-core/tools/platformio_lsh_static_config.py
custom_lsh_config = lsh_devices.toml
custom_lsh_device = kitchen
```

Create a `src` directory and copy the
[Arduino entry point](../examples/avr-board-matrix/src/main.cpp) to `src/main.cpp`. Then
create `lsh_devices.toml` in the consumer project with the guided scaffold. Run
`platformio pkg install` once first if the package has not yet been downloaded into
`.pio/libdeps`:

```bash
platformio pkg install
python3 .pio/libdeps/kitchen_release/lsh-core/tools/generate_lsh_static_config.py \
  --init-config lsh_devices.toml \
  --preset controllino-maxi/fast-msgpack \
  --device-key kitchen \
  --relays 4 \
  --buttons 4 \
  --indicators 1
```

Build with `platformio run -e kitchen_release`. The command above also writes
`.vscode/lsh_devices.schema.json`, a project-specific autocomplete schema that lists the
actuator, group and scene names in your TOML.

A compact hand-written profile looks like this:

```toml
#:schema ./.vscode/lsh_devices.schema.json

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
long = { after = "900ms", action = "off", target = "ceiling" }
super_long = { action = "all_off" }

[devices.kitchen.indicators.ceiling_led]
pin = "D0"
when = "ceiling"
```

The hook validates the TOML, writes generated headers, adds the selected `LSH_BUILD_*`
macro, appends the generated include path, and applies the merged semantic options,
advanced defines and raw build flags.

For a local checkout or submodule, keep the same TOML but point the hook at that
checkout instead, for example
`extra_scripts = pre:../lsh-core/tools/platformio_lsh_static_config.py`.

From the root of an lsh-core source checkout, these are independent generator commands.
Replace `path/to/lsh_devices.toml` with your own file:

```bash
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --check
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --list-devices
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --device kitchen
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --print-platformio-defines kitchen
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --print-stack-config
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --print-stack-report
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --doctor
# Rewriting removes comments except the editor schema directive.
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --format-config
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --check-format
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --write-vscode-schema
python3 tools/generate_lsh_static_config.py path/to/lsh_devices.toml --print-project-json-schema
python3 tools/generate_lsh_static_config.py --print-json-schema
python3 tools/generate_lsh_static_config.py --init-config path/to/lsh_devices.toml
```

Python 3.11+ is required by the project tooling.

The AVR serial RX and TX rings each need at least two bytes. Debug and benchmark output
should use a separate UART from the bridge. Stack export requires a positive ping
interval and a larger connection timeout. A zero ping interval is core-only.

Auto-off accepts up to 2,147,483,647 ms. The remaining half of the 32-bit clock cycle
gives the scanner time to observe the deadline across rollover. Super-long scenes may
turn protected relays on. They may only switch off or toggle unprotected relays. This
rule also covers indirect effects. A super-long scene cannot turn on or toggle an output
if its interlock would turn off a protected relay, including during local fallback. Keep
the interlock and choose a different scene. If a relay is named `all_off`, `off`, `none`
or `disabled`, use an explicit `target`, `action` or `enabled` field for super-long
clicks.

A pulse must last at least as long as the effective actuator debounce (100 ms by
default). The generator checks known timings. The compiler checks the final value after
any external build flags have been applied.

## Stack Export

The standard Bridge topic layout has room for a device name of up to 240 ASCII
characters. Longer names can still be used with a standalone Core up to its own 255-byte
limit.

`--print-stack-config` emits a single JSON document derived from the same normalized
TOML model used for firmware generation. It is intended to remove drift between the
controller profile, one `lsh-bridge` build per controller, the coordinator config, and
the Node-RED wrapper.

The export includes:

- per-device `lsh-bridge` PlatformIO build flags for capacities, topic names, selected
  serial codec, derived reference MQTT codec, mirrored serial timing and LSH QoS policy;
- a controller contract with stable button and actuator names mapped to runtime ids, so
  stack-level tools can accept readable names instead of numeric ids;
- a coordinator-ready `systemConfig` device list, runtime options and exact MQTT
  subscription map;
- a Node-RED-friendly `systemConfigJson` string for the `lsh-logic` editor;
- unmapped network-click placeholders, because the core TOML knows which buttons use the
  network path but cannot infer coordinator-side actor targets;
- footprint facts such as packed state bytes, network-click slots, auto-off/pulse counts
  and interlock edge counts.

`--print-stack-report` renders the same facts as human-readable bring-up notes. Use it
in CI logs or while tuning a profile before copying the generated build flags into the
bridge PlatformIO environment.

Deployment-level choices such as MQTT JSON vs MsgPack, Node-RED context exports and
network-click actor targets belong in the public `labo-smart-home` stack composer, not
in `lsh_devices.toml`. This file stays focused on the controller firmware profile.

## Editor Autocomplete

Use a schema file inside the same workspace as the consumer project. This keeps
Taplo-based VS Code extensions, including Even Better TOML, away from paths outside the
opened folder.

```bash
python3 path/to/lsh-core/tools/generate_lsh_static_config.py lsh_devices.toml --write-vscode-schema
```

Then keep the directive at the top of `lsh_devices.toml`:

```toml
#:schema ./.vscode/lsh_devices.schema.json
```

The generated schema is project-specific: it suggests the actual actuator, group and
scene names already present in the TOML file. Re-run the command after adding or
renaming resources.

## Presets

`preset` is the recommended starting point. It selects conservative defaults that can
still be overridden later.

| Preset                          | Board defaults                                 | Codec   | Fast I/O |
| ------------------------------- | ---------------------------------------------- | ------- | -------- |
| `controllino-maxi/fast-msgpack` | `Controllino.h`, `Serial2` bridge, pin aliases | MsgPack | on       |
| `controllino-maxi/fast-json`    | `Controllino.h`, `Serial2` bridge, pin aliases | JSON    | on       |
| `arduino-generic/msgpack`       | `Arduino.h`, `Serial` bridge                   | MsgPack | off      |
| `arduino-generic/json`          | `Arduino.h`, `Serial` bridge                   | JSON    | off      |

## AVR Board Matrix

Controllino is a supported board family, but it is not required. For non-Controllino
hardware, use the generic presets and keep the first profile conservative:

```toml
schema_version = 2
preset = "arduino-generic/json"

[controller]
hardware_include = "Arduino.h"
debug_serial = "Serial"
bridge_serial = "Serial"

[features]
fast_io = false
```

The repository keeps a CI-backed smoke matrix in `examples/avr-board-matrix`:

| Board / family          | PlatformIO board | Profile            | Fast I/O | Status                  |
| ----------------------- | ---------------- | ------------------ | -------- | ----------------------- |
| Arduino Mega 2560       | `megaatmega2560` | `mega2560_fast`    | on       | supported               |
| Arduino Uno             | `uno`            | `atmega328p_basic` | off      | supported, conservative |
| Arduino Nano ATmega328P | `nanoatmega328`  | `atmega328p_basic` | off      | supported, conservative |

The Controllino Maxi path is covered separately by `examples/multi-device-project`,
because that profile intentionally uses Controllino-specific headers, aliases and
optional board helpers.

Boards outside this matrix can still work when they provide the standard Arduino AVR API
and enough flash/RAM, but treat them as unverified until they build and pass static
analysis in your own CI.

Choose one pin per resource. To use an alternative below, replace the active line with
one of the commented lines. Each comment on the right shows its expansion:

```toml
pin = "R0"   # CONTROLLINO_R0
# pin = "A0"   # CONTROLLINO_A0
# pin = "D6"   # CONTROLLINO_D6
# pin = "IN0"  # CONTROLLINO_IN0
```

Use `pin = "raw:MY_PIN_EXPR"` when a symbol intentionally looks like an alias but must
be passed through unchanged.

## Project Sections

### `schema_version`

Always set:

```toml
schema_version = 2
```

Schema v2 is the public, ergonomic dialect. Old generated internals are not part of the
user contract.

### `[generator]`

Optional. Defaults are good for most PlatformIO projects.

| Field                         | Default                          | Meaning                                               |
| ----------------------------- | -------------------------------- | ----------------------------------------------------- |
| `output_dir`                  | `"include"`                      | Generated output directory relative to the TOML file. |
| `config_dir`                  | `"lsh_configs"`                  | Generated subdirectory inside `output_dir`.           |
| `user_config_header`          | `"lsh_user_config.hpp"`          | Generated public router header.                       |
| `static_config_router_header` | `"lsh_static_config_router.hpp"` | Generated internal two-pass router header.            |
| `id_lock_file`                | `"lsh_devices.lock.toml"`        | Generated stable-ID lockfile beside the TOML config.  |

### `[controller]`

Project-wide hardware defaults.

| Field                     | Meaning                                                     |
| ------------------------- | ----------------------------------------------------------- |
| `hardware_include`        | Board header. Bare names become angle-bracket includes.     |
| `debug_serial`            | Debug serial object, for example `Serial`.                  |
| `bridge_serial`           | Controller-to-bridge serial object, for example `Serial2`.  |
| `disable_rtc`             | Emit Controllino RTC chip-select disable during setup.      |
| `disable_eth`             | Emit Controllino Ethernet chip-select disable during setup. |
| `controllino_pin_aliases` | Enable or disable `R0` / `A0` / `D0` / `IN0` expansion.     |

### `[features]`

Semantic feature switches. These are preferred over raw `CONFIG_*` defines.

| Field                         | Values                       | Meaning                                                         |
| ----------------------------- | ---------------------------- | --------------------------------------------------------------- |
| `codec`                       | `"msgpack"` or `"json"`      | Serial payload codec.                                           |
| `fast_io`                     | bool                         | Apply one fast-I/O policy to buttons, actuators and indicators. |
| `fast_buttons`                | bool                         | Override fast input reads only.                                 |
| `fast_actuators`              | bool                         | Override fast actuator writes only.                             |
| `fast_indicators`             | bool                         | Override fast indicator writes only.                            |
| `bench`                       | bool                         | Enable the developer loop benchmark.                            |
| `bench_iterations`            | integer                      | Benchmark loop count.                                           |
| `aggressive_constexpr_ctors`  | `true`, `false`, or `"auto"` | Constructor constexpr policy.                                   |
| `etl_profile_override_header` | string or `false`            | Optional consumer ETL profile override header.                  |

### `[timing]`

Durations accept integers in milliseconds or strings ending in `ms`, `s`, `m` or `h`.

| Field                                 | Meaning                                                       |
| ------------------------------------- | ------------------------------------------------------------- |
| `actuator_debounce`                   | Minimum interval between actuator switches. `0ms` is allowed. |
| `button_debounce`                     | Button debounce threshold.                                    |
| `scan_interval`                       | Minimum elapsed time between input scan passes.               |
| `long_click`                          | Default long-click threshold.                                 |
| `super_long_click`                    | Default super-long-click threshold.                           |
| `network_click_timeout`               | Compatibility default for network-click timeouts.             |
| `network_click_ack_timeout`           | ACK timeout before local fallback is applied.                 |
| `network_click_confirm_retry_timeout` | Retry budget for `NETWORK_CLICK_CONFIRM` after ACK.           |
| `ping_interval`                       | Bridge ping interval.                                         |
| `connection_timeout`                  | Bridge liveness timeout.                                      |
| `bridge_boot_retry`                   | BOOT retry interval.                                          |
| `bridge_state_timeout`                | Timeout while waiting for bridge state request.               |
| `post_receive_delay`                  | Quiet window after bridge-side state changes.                 |
| `network_click_check_interval`        | Pending network-click polling interval.                       |
| `auto_off_check_interval`             | Auto-off scan interval.                                       |

After conversion to milliseconds, actuator/button debounce, post-receive delay and
network-click check interval fit in 8 bits (at most 255 ms). The other timing fields fit
in 16 bits. The ping interval can reach 65,534 ms with an explicit connection timeout,
or 65,335 ms with the default 200 ms margin.

`long_click` and `super_long_click` are also propagated into generated static button
scanner templates for actions that do not define their own `after` / `time` value.

### `[serial]`

Serial transport tuning.

| Field                        | Meaning                                               |
| ---------------------------- | ----------------------------------------------------- |
| `debug_baud`                 | Debug UART baud rate.                                 |
| `bridge_baud`                | Controller-to-bridge UART baud rate.                  |
| `timeout`                    | Compatibility serial timeout.                         |
| `msgpack_frame_idle_timeout` | Timeout used to discard incomplete MsgPack frames.    |
| `max_rx_payloads_per_loop`   | Maximum complete bridge payloads dispatched per loop. |
| `max_rx_bytes_per_loop`      | Maximum raw UART bytes drained per loop.              |
| `flush_after_send`           | Force serial flush after sends.                       |
| `rx_buffer_size`             | Emits `-D SERIAL_RX_BUFFER_SIZE=<value>`.             |
| `tx_buffer_size`             | Emits `-D SERIAL_TX_BUFFER_SIZE=<value>`.             |

Serial timeouts and the per-loop payload count fit in 8 bits. The per-loop byte count
and UART buffer sizes fit in 16 bits. The editor schema bounds integer millisecond
values; the generator also validates strings after unit conversion.

### `[advanced]`

Advanced overrides. Most profiles should stay on semantic fields.

```toml
[advanced]
build_flags = ["-flto=auto"]

[advanced.defines]
CONFIG_COM_SERIAL_MAX_RX_BYTES_PER_LOOP = 64
```

Device sections also support `[devices.<key>.features]`, `[devices.<key>.timing]`,
`[devices.<key>.serial]` and `[devices.<key>.advanced]`. Device values override project
defaults.

## Devices

Each `[devices.<key>]` declares one buildable firmware profile. The key is the
PlatformIO selector used by `custom_lsh_device`.

```toml
[devices.kitchen]
name = "kitchen"
```

Common device fields:

| Field                     | Meaning                                                    |
| ------------------------- | ---------------------------------------------------------- |
| `name`                    | Runtime device name sent on the wire. Defaults to the key. |
| `build_macro`             | Advanced override for the generated `LSH_BUILD_*` macro.   |
| `hardware_include`        | Device-specific board header.                              |
| `debug_serial`            | Device-specific debug serial object.                       |
| `bridge_serial`           | Device-specific bridge serial object.                      |
| `config_include`          | Advanced generated constants header path.                  |
| `static_config_include`   | Advanced generated static profile header path.             |
| `disable_rtc`             | Device override for Controllino RTC disable.               |
| `disable_eth`             | Device override for Controllino Ethernet disable.          |
| `controllino_pin_aliases` | Device override for pin alias expansion.                   |

Custom generated header paths must be relative, end in `.h` or `.hpp`, and contain only
safe file-name segments.

The generated router requires exactly one profile macro at compile time. Defining two
`LSH_BUILD_*` macros is rejected instead of silently selecting the first profile.

## Actuators

Actuators are named TOML tables:

```toml
[devices.kitchen.actuators.ceiling]
pin = "R0"
auto_off = "30m"
```

| Field                | Required | Meaning                                                               |
| -------------------- | -------- | --------------------------------------------------------------------- |
| `id`                 | no       | Public wire ID. Omit to auto-assign a deterministic ID.               |
| `pin`                | yes      | Arduino pin expression or board alias.                                |
| `default`            | no       | Start ON.                                                             |
| `protected`          | no       | Exclude from global super-long OFF.                                   |
| `auto_off`           | no       | Auto-off duration.                                                    |
| `auto_off_ms`        | no       | Auto-off duration in milliseconds.                                    |
| `pulse`              | no       | Momentary output duration, for example `300ms`.                       |
| `pulse_ms`           | no       | Momentary output duration in milliseconds.                            |
| `interlock`          | no       | Actuator or list of actuators to switch OFF before this one turns ON. |
| `directed_interlock` | no       | Allow an intentionally one-way `interlock` edge.                      |

When `id` is omitted, the generator writes `lsh_devices.lock.toml` and reuses that
locked value on future runs. Commit the lockfile with the TOML profile so public wire
IDs remain stable even when resources are reordered or inserted.

Use either the duration form or its `_ms` compatibility form, never both on the same
actuator. Do not reuse a physical pin across actuators, buttons or indicators because
each generated peripheral configures it directly. The generator rejects identical pin
expressions; distinct board aliases that resolve to the same pin remain the profile
author's responsibility.

`pulse` is for hardware that must receive a short ON pulse, such as a strike, bell or
garage input. Any generated ON command, including serial commands from the bridge,
starts or restarts the pulse countdown. OFF cancels a pending pulse and switches the
output off. Use `auto_off` instead when the relay is a regular latched output that
should stay ON but have a guard timer. Pulse outputs must boot OFF (`default = false`)
so every ON interval is owned by the generated countdown.

`interlock` is resolved at generation time. Direct actuator-level declarations must be
reciprocal unless `directed_interlock = true` is set, so accidental one-way motor
interlocks fail before compilation. Prefer interlock groups for the common case:

```toml
[devices.kitchen.interlocks.blind]
actuators = ["blind_up", "blind_down"]
```

The emitted setter turns listed peers OFF before turning the selected actuator ON. If
debounce rejects a peer's OFF transition, the selected output remains OFF rather than
violating the interlock. The same rule is used by local clicks, scenes, packed bridge
state and direct serial commands. Two interlocked actuators therefore cannot both use
`default = true`.

## Groups and Scenes

Groups are local aliases for actuator lists. They are configuration conveniences; the
generated code receives the expanded actuator indexes directly.

```toml
[devices.kitchen.groups.worktop]
targets = ["left_strip", "right_strip"]

[devices.kitchen.buttons.worktop]
pin = "A1"
short = { group = "worktop" }
long = { action = "off", group = "worktop" }
```

Scenes are deterministic steps. `off` runs first, then `on`, then `toggle`, so the
generated code stays predictable even when a scene mixes operations.

```toml
[devices.kitchen.scenes.cooking]
off = "ambient"
on = ["worktop", "ceiling"]
toggle = "extractor"

[devices.kitchen.buttons.scene]
pin = "A2"
short = { scene = "cooking" }
```

Scene entries may name actuators or groups. If an actuator and a group share the same
name, the scene is rejected as ambiguous; explicit `group = ...` action fields do not
have that ambiguity.

## Buttons

Buttons use `[devices.<key>.buttons.<name>]`. Button, actuator and indicator names are
independent: the same logical name may be reused in each family, and actuator references
still resolve only against `actuators`.

```toml
[devices.kitchen.buttons.door]
pin = "A0"
short = "ceiling"
long = { after = "900ms", action = "off", target = "ceiling" }
super_long = { action = "all_off" }
```

| Field        | Required  | Meaning                                |
| ------------ | --------- | -------------------------------------- |
| `id`         | no        | Public wire ID. Omit to auto-assign.   |
| `pin`        | yes       | Arduino pin expression or board alias. |
| `short`      | usual use | Short-click behavior.                  |
| `long`       | no        | Long-click behavior.                   |
| `super_long` | no        | Super-long-click behavior.             |

Target shorthands (replace the active line to try an alternative):

```toml
short = "relay_a"
# short = ["relay_a", "relay_b"]
# short = { target = "relay_a" }
# short = { targets = ["relay_a", "relay_b"] }
# short = { group = "room" }
# short = { scene = "evening" }
# short = false
```

Long-click actions (replace the active line to try an alternative):

```toml
long = "relay_a"                                      # toggle target
# long = ["relay_a", "relay_b"]                         # toggle targets
# long = { action = "on", targets = ["relay_a"] }
# long = { action = "off", target = "relay_a", after = "900ms" }
# long = { action = "off", group = "room" }
# long = { scene = "evening", after = "900ms" }
# long = { network = true, fallback = "do_nothing" }
# long = { enabled = false }
```

Supported long actions: `toggle`, `on`, `off`. A long group toggle sets the whole group
ON when fewer than half are ON and OFF otherwise (including a tie). A short group toggle
inverts each target independently.

Super-long actions (replace the active line to try an alternative):

```toml
super_long = { action = "all_off" }
# super_long = { action = "off", targets = ["relay_a", "relay_b"] }
# super_long = { action = "off", group = "room" }
# super_long = { scene = "shutdown" }
# super_long = { network = true, fallback = "do_nothing" }
# super_long = { enabled = false }
```

Supported super-long actions:

- `all_off`: switch off every unprotected actuator.
- `off`: switch off only the listed targets. A target name, a nonempty list or a table
  with targets or groups and no action selects the same behavior. Protected actuators
  are rejected in a selective action.

Network-click options on `long` and `super_long`:

| Field      | Values                        | Meaning                                 |
| ---------- | ----------------------------- | --------------------------------------- |
| `network`  | bool                          | Send the click through the bridge path. |
| `fallback` | `local`, `do_nothing`, `none` | Behavior if the network path fails.     |

If no enabled action uses `network = true`, the generated profile compiles out the
network-click runtime for that device.

## Indicators

Indicators are named TOML tables:

```toml
[devices.kitchen.indicators.ceiling_led]
pin = "D0"
when = "ceiling"
```

Accepted `when` forms (replace the active line to try an alternative):

```toml
when = "relay_a"
# when = ["relay_a", "relay_b"]
# when = { any = ["relay_a", "relay_b"] }
# when = { all = ["relay_a", "relay_b"] }
# when = { majority = ["relay_a", "relay_b", "relay_c"] }
```

Use `when` instead of manually pairing target lists with a separate mode field.

## Generator Helpers

The generator includes project helpers that do not change runtime behavior:

- `--print-json-schema` prints the editor schema also committed as
  `docs/lsh_devices.schema.json`.
- `--print-project-json-schema` prints the same schema specialized with the device,
  actuator, group and scene names from one TOML file.
- `--write-vscode-schema [PATH]` writes that project-specific schema. Without a path, it
  uses `.vscode/lsh_devices.schema.json` beside the TOML file, matching the scaffold's
  `#:schema` directive.
- `--init-config PATH` writes a guided starter profile. Use `--preset`, `--device-key`,
  `--device-name`, `--relays`, `--buttons`, `--indicators` and `--force` to tune the
  generated file. Use `--no-vscode-schema` to skip the editor schema.
- `--doctor` prints non-fatal advice, such as automatic IDs without a committed lockfile
  or raw defines that have semantic schema v2 fields.
- `--format-config` rewrites TOML into deterministic table order. It preserves the
  `#:schema` editor directive; the canonical output is otherwise comment-free.
- `--check-format` fails when TOML formatting is stale.
- `python3 tools/migrate_lsh_config.py old.toml --output lsh_devices.toml` performs a
  one-shot conversion from old TOML to schema v2. The main generator itself does not
  accept legacy profiles.

Use the generic schema when documenting the public format. Use the project-specific
schema in consumer repositories, because it gives autocomplete for the names that matter
while still allowing new resources to be added before the schema is refreshed.

## Validation

The generator fails before compilation when it finds:

- malformed TOML;
- unsupported schema v2 fields, which catches typos early;
- invalid C++ identifiers or preprocessor macro names;
- duplicate names or IDs;
- duplicate pin expressions across actuators, buttons or indicators;
- more than 255 actuators, buttons, indicators or combined long/super-long network slots
  in one profile;
- IDs or timing overrides outside generated field widths;
- unknown actuator references;
- duplicated targets in one action;
- disabled actions that still contain active options;
- scenes that assign the same actuator to conflicting operations;
- duration aliases such as `pulse`/`pulse_ms`, `auto_off`/`auto_off_ms` or
  `time`/`time_ms` used together;
- pulse actuators combined with `auto_off` or configured to boot ON;
- interlock declarations that reference unknown actuators, themselves or an unmarked
  asymmetric peer;
- interlocked actuators that are both configured to boot ON;
- runtime device names that are not valid ASCII MQTT topic segments;
- enabled long clicks with no local target and no network action;
- super-long selective actions that target protected actuators;
- super-long thresholds that are not greater than long-click thresholds;
- indicators with no targets;
- removed internal defines such as `LSH_NETWORK_CLICKS` or
  `LSH_COMPACT_ACTUATOR_SWITCH_TIMES`;
- unsafe C++ pin or serial expressions;
- malformed or unsafe explicit C++ include operands;
- generated paths that collide with the input, the ID lock, another output or an include
  guard, and header paths that escape the output directory.

A stack export also requires unique runtime device names among its selected profiles. An
imported unsigned C++ baud rate or timing literal may use decimal, hexadecimal, binary
or octal notation and an integer suffix such as `U` or `UL`.

This keeps configuration mistakes close to the TOML and avoids defensive runtime lookup
tables on AVR.

## Generated Code Strategy

The generated profile specializes static facts for each controller:

- resource capacities are preprocessor constants;
- device name and serial objects are generated as C++ `constexpr` values;
- IDs and reverse-ID lookups use compares and ranges. Larger sparse sets can use a
  switch; the AVR compiler may place its lookup table in SRAM;
- auto-off timers are branch-grouped by equal duration;
- button objects retain their pin binding and dynamic click-detection state;
- generated actuator wrappers centralize pulse and interlock behavior, so local clicks
  and bridge commands cannot drift semantically;
- generated action paths pass actuator indexes as compile-time constants;
- click actions, network fallback routing, scanning, indicator refreshes and auto-off
  sweeps are emitted as topology-specialized code;
- DEVICE_DETAILS JSON and serial-framed MsgPack payloads are pre-serialized at
  generation time and stored in flash on AVR targets. Release builds stream the selected
  payload in a loop. Debug builds can unroll writes for payloads up to 128 bytes;
- network-click pools are sized exactly and compiled out when unused;
- compact actuator switch-time storage is selected automatically when actuator debounce
  is disabled and only auto-off actuators need switch timestamps.

Commit generated headers if the target build environment will not run the generator.
Otherwise, treat `lsh_devices.toml` as the source of truth.

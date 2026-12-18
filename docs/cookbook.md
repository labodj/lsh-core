# lsh-core Configuration Cookbook

Open your existing `lsh_devices.toml` in a text editor. Keep the names, pins and lock
file for anything already wired. Change just the field you need. The Maxi recipes below
work together in order. When copying a recipe into an existing installation, edit any
matching table in place and use free pins.

For a complete file that combines several recipes, see
[`examples/cookbook/lsh_devices.toml`](../examples/cookbook/lsh_devices.toml).

## Create a New Device File

For a new project, first follow the
[registry quick start](./static-toml-config.md#quick-start) through
`platformio pkg install`. Run the following commands in the directory containing your
project's `platformio.ini`. In a Bash or other POSIX shell, set:

```bash
GENERATOR=.pio/libdeps/kitchen_release/lsh-core/tools/generate_lsh_static_config.py
```

For another environment, replace `kitchen_release` with its PlatformIO name. In an
lsh-core **source checkout**, use `GENERATOR=tools/generate_lsh_static_config.py` from
the repository root instead. On other shells, use the actual generator path in place of
`"$GENERATOR"` below.

If the quick start or launcher already created `lsh_devices.toml`, keep it and skip
initialization. To create a new file:

```bash
python3 "$GENERATOR" --init-config lsh_devices.toml \
  --preset controllino-maxi/fast-msgpack \
  --device-key kitchen \
  --device-name kitchen \
  --relays 4 \
  --buttons 4 \
  --indicators 1
```

The scaffold writes:

- `lsh_devices.toml`
- `.vscode/lsh_devices.schema.json`

Keep this line at the top of the TOML file:

```toml
#:schema ./.vscode/lsh_devices.schema.json
```

After renaming actuators, groups or scenes, refresh the project-specific schema:

```bash
python3 "$GENERATOR" lsh_devices.toml --write-vscode-schema
```

## One Relay, One Button, One Indicator

```toml
schema_version = 3
preset = "controllino-maxi/fast-msgpack"

[devices.kitchen]
name = "kitchen"

[devices.kitchen.actuators.ceiling]
pin = "R0"

[devices.kitchen.buttons.door]
pin = "A0"
short = "ceiling"

[devices.kitchen.indicators.ceiling_led]
pin = "D0"
when = "ceiling"
```

This is the smallest practical local loop: a short press toggles the relay and the
indicator mirrors it.

## Change a button or a hold time

To move a light between two existing buttons, exchange their short actions. Leave both
pin assignments in place. Add either or both timed actions to the same button. This
second button uses 900 ms for this hold, overriding the device value of 700 ms and the
global value of 500 ms.

```toml
[timing]
long_click = "500ms"
super_long_click = "2s"

[devices.kitchen.timing]
long_click = "700ms"

[devices.kitchen.buttons.side]
pin = "A7"
short = "ceiling"
long = { after = "900ms", action = "on", targets = "ceiling" }
super_long = { action = "off", targets = "ceiling" }
```

With only a short action, the light changes on press after debounce. Adding a timed
action moves the short action to release, provided no hold threshold fired. A continuous
hold can switch this light on at 900 ms and off at 2 s. Without custom values, long and
super-long use 400 ms and 1 s.

## Auto-Off Guard

```toml
[devices.kitchen.actuators.worktop]
pin = "R1"
auto_off = "45m"
```

Use `auto_off` for regular latched outputs that may be left on accidentally. The relay
still behaves like an ordinary ON/OFF actuator. The generated runtime only adds the
guard timer.

## Momentary Pulse Output

```toml
[devices.kitchen.actuators.door_strike]
pin = "R2"
pulse = "300ms"

[devices.kitchen.buttons.strike]
pin = "A1"
short = "door_strike"
```

Use `pulse` for strikes, bells and inputs that must receive a short ON impulse. Any
generated ON path starts or restarts the pulse. OFF cancels it.

## Local Groups

```toml
[devices.kitchen.actuators.ambient]
pin = "R3"

[devices.kitchen.groups]
main_lights = ["ceiling", "worktop", "ambient"]

[devices.kitchen.buttons.main]
pin = "A2"
short = "main_lights"
long = { action = "off", targets = "main_lights" }
```

To have this button operate only the worktop light, change `short` to `"worktop"`. Keep
the group definition if another action still uses it. Choose names distinct from your
relays. Remove a member once in the group and all its buttons, scenes and indicators
follow. A short action inverts each relay independently. For a long group toggle, all
relays switch ON if fewer than half are ON. Otherwise all switch OFF, including on a
tie.

## Scenes

```toml
[devices.kitchen.scenes.cooking]
off = "ambient"
on = ["ceiling", "worktop"]

[devices.kitchen.buttons.scene]
pin = "A3"
short = { scene = "cooking" }
```

Scene steps always run in this order: `off`, then `on`, then `toggle`. That ordering
keeps mixed scenes deterministic.

## Selective Super-Long Off

```toml
[devices.kitchen.buttons.bedtime]
pin = "A4"
super_long = "main_lights"
```

Use this when a panel should shut down a known set of outputs but must not touch the
whole device.

## Global Super-Long Off With Protected Relays

```toml
[devices.kitchen.actuators.service]
pin = "R6"
protected = true

[devices.kitchen.buttons.shutdown]
pin = "A6"
short = "ceiling"
super_long = { action = "all_off" }
```

`all_off` switches off every unprotected actuator. Mark service outputs, technical
relays or always-on circuits as `protected = true`.

## Network Click Without Local Fallback

```toml
[devices.kitchen.buttons.logic_only]
pin = "A5"
long = { network = true, fallback = "do_nothing" }
```

This sends the click through the bridge path and does nothing locally if the network
path fails. If a button needs to keep acting locally when the network is down, combine
`network = true`, `fallback = "local"` and local targets. Pair the press with a
[coordinator rule](https://github.com/labodj/labo-smart-home/blob/main/examples/README.md#control-another-room)
using the same controller, button name and press type. If you implement your own
coordinator, handle that event there.

## Motor Direction Interlock

```toml
[devices.kitchen.actuators.blind_up]
pin = "R4"

[devices.kitchen.actuators.blind_down]
pin = "R5"

[devices.kitchen.interlocks.blind]
actuators = ["blind_up", "blind_down"]
```

When one interlocked actuator turns ON, the generated setter turns its peer OFF first.
The rule is applied consistently to local clicks, scenes and bridge commands.

## Indicator Modes

```toml
[devices.kitchen.indicators.any_light_led]
pin = "D1"
when = { any = "main_lights" }

[devices.kitchen.indicators.cooking_led]
pin = "D2"
when = { all = ["ceiling", "worktop"] }

[devices.kitchen.indicators.majority_led]
pin = "D3"
when = { majority = "main_lights" }
```

Use a group with `any`, `all` or `majority` to keep the indicator in sync when you
change its members.

Indicators are computed directly from generated actuator references. Use the mode that
matches the panel label instead of adding external logic.

## Generic Arduino AVR Board

```toml
schema_version = 3
preset = "arduino-generic/json"

[controller]
hardware_include = "Arduino.h"
debug_serial = "Serial"
bridge_serial = "Serial"

[features]
fast_io = false

[devices.bench]
name = "bench"

[devices.bench.actuators.relay]
pin = "6"

[devices.bench.buttons.button]
pin = "2"
short = "relay"
```

Start generic boards with numeric Arduino pins and `fast_io = false`. Once the profile
builds and passes static analysis, enable faster codecs or direct-port I/O deliberately.

## Check changes before building

Run these commands from the project directory. Check the names, members, thresholds and
local fallback before you build the affected environment.

```bash
python3 "$GENERATOR" lsh_devices.toml --explain
python3 "$GENERATOR" lsh_devices.toml --doctor
python3 "$GENERATOR" lsh_devices.toml --write-vscode-schema
python3 "$GENERATOR" lsh_devices.toml
python3 "$GENERATOR" lsh_devices.toml --check
```

Formatting is optional. If you pasted the recipes in this guide's order, the following
check can report `stale-format` even when the configuration is valid. It checks the
layout without rewriting your file.

```bash
python3 "$GENERATOR" lsh_devices.toml --check-format
```

The optional rewrite flag `--format-config` removes comments except for the editor
schema directive. Try it only on a copy. Normal generation keeps the TOML intact. Save
both `lsh_devices.toml` and `lsh_devices.lock.toml`.

# lsh-core multi-device PlatformIO example

This example is a practical way to see how a typical `lsh-core` consumer is laid out
with the public schema v2 TOML configuration.

The important files are:

- `lsh_devices.toml`: human-authored device topology and semantic feature options
- `lsh_devices.lock.toml`: generated stable public IDs; keep it committed
- `platformio.ini`: PlatformIO environments and the static-config pre-build hook
- `include/lsh_user_config.hpp`: generated profile router
- `include/lsh_static_config_router.hpp`: generated internal two-pass static-profile
  router
- `include/lsh_configs/*_config.hpp`: generated per-device compile-time options
- `include/lsh_configs/*_static_config.hpp`: generated static topology and behavior
  implementation
- `src/main.cpp`: standard Arduino entry point calling `lsh::core::setup()` and
  `lsh::core::loop()`

Do not edit the generated headers by hand. Edit `lsh_devices.toml` and rebuild. When IDs
are omitted, the generator updates `lsh_devices.lock.toml`; commit that file with the
TOML profile so bridge-facing IDs stay stable.

## Build

From the `lsh-core` repository root:

```bash
platformio run -d examples/multi-device-project -e J1_release
platformio run -d examples/multi-device-project -e J1_debug
platformio run -d examples/multi-device-project -e J2_release
platformio run -d examples/multi-device-project -e J2_debug
```

## Profiles

- `J1_release`: leaner MsgPack profile with local behavior and no network-click actions
- `J2_release`: MsgPack profile with network-click actions enabled
- debug profiles add `LSH_DEBUG` and keep the debug serial path active

Both profiles inherit the `controllino-maxi/fast-msgpack` preset, matching the AVR
priority used by this repository: runtime speed first, SRAM second and flash third.

The selected controller is set with `custom_lsh_device` in each environment. The
pre-build hook reads that value, validates the TOML, generates the matching headers, and
adds the internal `LSH_BUILD_*` macro for the compiler.

## Adapting This Example

Build this example in the checkout. Its PlatformIO dependency and generator hook both
use paths relative to the repository root.

For your own controller, follow
[Create a Consumer Project](../../README.md#create-a-consumer-project) to generate an
independent project. Adjust the device name, buttons, relays and pins in its
`lsh_devices.toml`, then build it with the environment created for that project. The
profiles above show how to add network-click behavior after the local buttons work.

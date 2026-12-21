# Labo Smart Home · Core

One button, two possible relays. Copy this folder anywhere. Open it in PlatformIO and
choose **Build**, or run `platformio run` here. PlatformIO downloads the pinned Core
library on the first build. Use Python 3.11+. The output is
`.pio/build/kitchen_release/firmware.hex`. Building leaves connected boards untouched.

## Move the switch

1. Open [lsh_devices.toml](lsh_devices.toml).
2. Find `[devices.kitchen.buttons.door]`. Change `short = "ceiling"` to
   `short = "desk"`. The A0 button now targets R1 instead of R0.
3. Build again. Keep `lsh_devices.lock.toml` with the project so IDs stay stable. The
   files under `include/` are regenerated on every change.

Check the board and pin labels against your installation before uploading. This project
runs locally on a Controllino Maxi. The Bridge serial port remains available. No
launcher, network services or custom C++ are needed.

For extra compiler options, create `platformio.local.ini` beside `platformio.ini`. Use
`[local]` and `flags = -Wconversion` to try additional warnings. The common flags and
the configuration hook stay in place.

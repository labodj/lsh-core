#!/usr/bin/env bash
set -euo pipefail
package_path=$(realpath -m "${1:?pass an output path for the tested tarball}")
cd "$(dirname "$0")/../.."
smoke_dir=$(mktemp -d)
starter=$(mktemp -d)
trap 'rm -rf "$smoke_dir" "$starter"' EXIT

platformio pkg pack --output "$package_path"
python3 -m unittest discover -s .github/scripts
python3 .github/scripts/check_registry_package.py "$package_path"

mkdir -p "$smoke_dir/src"
cp examples/avr-board-matrix/src/main.cpp "$smoke_dir/src/main.cpp"
cp examples/avr-board-matrix/lsh_devices.toml "$smoke_dir/lsh_devices.toml"
cp examples/avr-board-matrix/lsh_devices.lock.toml "$smoke_dir/lsh_devices.lock.toml"
cat >"$smoke_dir/platformio.ini" <<EOF
[env:uno_release]
platform = atmelavr
framework = arduino
board = uno
lib_deps = file://$package_path
extra_scripts = pre:.pio/libdeps/uno_release/lsh-core/tools/platformio_lsh_static_config.py
custom_lsh_config = lsh_devices.toml
custom_lsh_device = atmega328p_basic
build_unflags = -std=gnu++11 -std=c++11
build_flags =
    -I include
    -std=gnu++17
    -D NDEBUG
EOF

platformio run -d "$smoke_dir" -e uno_release
test -f "$smoke_dir/include/lsh_user_config.hpp"
# Start from the published example, with just the library source redirected to
# the candidate package. Moving one switch must change the program, never its IDs.
tar -xzf "$package_path" -C "$starter" --strip-components=2 examples/one-button
sed "s|labodj/lsh-core @ [^ ]*|file://$package_path|" "$starter/platformio.ini" > "$starter/local.ini"
mv "$starter/local.ini" "$starter/platformio.ini"
platformio run -d "$starter"
hex="$starter/.pio/build/kitchen_release/firmware.hex"
cp "$hex" "$starter/first.hex"
cp "$starter/lsh_devices.lock.toml" "$starter/first.lock"
sed 's/^short = "ceiling"$/short = "desk"/' "$starter/lsh_devices.toml" > "$starter/moved.toml"
mv "$starter/moved.toml" "$starter/lsh_devices.toml"
platformio run -d "$starter"
cmp "$starter/first.lock" "$starter/lsh_devices.lock.toml"
if cmp -s "$starter/first.hex" "$hex"; then
  echo "Changing the relay did not change the firmware" >&2
  exit 1
fi
python3 "$starter/.pio/libdeps/kitchen_release/lsh-core/tools/generate_lsh_static_config.py" \
  --init-config "$starter/scaffold.toml" --device-key kitchen

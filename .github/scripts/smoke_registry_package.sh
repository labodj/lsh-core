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
mkdir -p "$starter/src"
cp examples/avr-board-matrix/src/main.cpp "$starter/src/"
awk '/^```ini$/{copy=1;next} copy && /^```$/{exit} copy' docs/static-toml-config.md |
  sed "s|labodj/lsh-core @ [^ ]*|file://$package_path|" > "$starter/platformio.ini"
platformio pkg install -d "$starter"
python3 "$starter/.pio/libdeps/kitchen_release/lsh-core/tools/generate_lsh_static_config.py" \
  --init-config "$starter/lsh_devices.toml" --device-key kitchen
platformio run -d "$starter" -e kitchen_release

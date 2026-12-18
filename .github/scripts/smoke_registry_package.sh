#!/usr/bin/env bash
set -euo pipefail
package_path=$(realpath -m "${1:?pass an output path for the tested tarball}")
cd "$(dirname "$0")/../.."
smoke_dir=$(mktemp -d)
trap 'rm -rf "$smoke_dir"' EXIT
starters="$(dirname "$package_path")/starters"

platformio pkg pack --output "$package_path"
python3 -m unittest discover -s .github/scripts
python3 .github/scripts/check_registry_package.py "$package_path"
python3 .github/scripts/build_starters.py "$package_path" "$starters"
if [[ "${DOCS_ONLY:-false}" == true ]]; then
  exit 0
fi

# Build from the same archives that users download. Redirect only the Core pin.
boards=(uno maxi)
if [[ "${FULL_MATRIX:-true}" == true ]]; then
  boards+=(mega2560 nano)
fi
for board in "${boards[@]}"; do
  python3 -m zipfile -e "$starters/lsh-core-$board.zip" "$smoke_dir"
  project="$smoke_dir/lsh-core-$board"
  sed "s|labodj/lsh-core @ [^ ]*|file://$package_path|" "$project/platformio.ini" > "$project/local.ini"
  mv "$project/local.ini" "$project/platformio.ini"
  platformio run -d "$project"
  test -s "$project/include/lsh_user_config.hpp"
done

# Moving one switch must change the program, never its IDs.
starter="$smoke_dir/lsh-core-maxi"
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

# The installed generator can start a separate project without sharing the Maxi lock.
generator="$starter/.pio/libdeps/kitchen_release/lsh-core/tools/generate_lsh_static_config.py"
trial="$smoke_dir/trial/lsh_devices.toml"
python3 "$generator" --init-config "$trial" --device-key kitchen
python3 "$generator" "$trial" --list-devices

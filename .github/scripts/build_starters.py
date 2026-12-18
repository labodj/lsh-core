#!/usr/bin/env python3
"""Build self-contained PlatformIO projects from the exact registry archive."""

import configparser
import json
import re
import sys
import tarfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

AVR = {
    "mega2560": ("Mega 2560", "mega2560_fast_release"),
    "uno": ("Uno", "uno_release"),
    "nano": ("Nano (ATmega328P)", "nano_release"),
}


def single_device(config: str, device: str) -> str:
    """Keep the original comments and pin order, omitting checkout-only schema hints."""
    header, *tables = re.split(r"(?m)(?=^\[devices\.)", config)
    header = re.sub(r"^#:schema .+\n+", "", header)
    prefixes = (f"[devices.{device}.", f"[devices.{device}]")
    selected = "".join(table for table in tables if table.startswith(prefixes))
    result = (header + selected).rstrip() + "\n"
    if list(tomllib.loads(result)["devices"]) != [device]:
        message = f"Expected just the {device} profile"
        raise ValueError(message)
    return result


def check_dependencies(ini: str, board: str, version: str) -> None:
    """Every ZIP must resolve its own dependencies on a clean machine."""
    pins = re.findall(r"(?m)^\s*labodj/lsh-core @ (\S+)$", ini)
    if pins != [version] or any(path in ini for path in ("file://", "symlink://", "../", "..\\")):
        message = f"Expected a standalone {board} project pinned to {version}"
        raise ValueError(message)


def build(package: tarfile.TarFile, output: Path) -> None:
    """Reuse the Maxi starter and take board and device IDs from the AVR profiles."""

    def read(name: str) -> str:
        member = package.extractfile(name)
        if member is None:
            raise ValueError(name)
        return member.read().decode("utf-8")

    version = json.loads(read("library.json"))["version"]
    starter = {
        name: read("examples/one-button/" + name)
        for name in ("README.md", "lsh_devices.toml", "platformio.ini", "src/main.cpp")
    }

    def write(board: str, files: dict[str, str]) -> None:
        check_dependencies(files["platformio.ini"], board, version)
        folder = f"lsh-core-{board}"
        with ZipFile(output / f"{folder}.zip", "w") as archive:
            for name, text in files.items():
                archive.writestr(ZipInfo(f"{folder}/{name}"), text, ZIP_DEFLATED)

    output.mkdir(parents=True, exist_ok=True)
    write("maxi", starter)
    matrix = configparser.ConfigParser(interpolation=None)
    matrix.read_string(read("examples/avr-board-matrix/platformio.ini"))
    for slug, (label, env) in AVR.items():
        profile = matrix[f"env:{env}"]
        device = profile["custom_lsh_device"]
        files = starter.copy()
        ini = files["platformio.ini"].replace("kitchen_release", env)
        for key in ("board", "custom_lsh_device"):
            ini, count = re.subn(rf"(?m)^{key} = .+$", f"{key} = {profile[key]}", ini)
            if count != 1 or f"[env:{env}]" not in ini:
                message = f"Check {key} in the starter for {env}"
                raise ValueError(message)
        files["platformio.ini"] = re.sub(r"(?m)^ +controllino-plc/.*\n", "", ini)
        for name in ("lsh_devices.toml", "lsh_devices.lock.toml"):
            source = read("examples/avr-board-matrix/" + name)
            files[name] = single_device(source, device)
        controller = tomllib.loads(files["lsh_devices.toml"])["devices"][device]
        actions = (
            "The short action runs on release. Holding the button runs the entry scene.\n"
            "It turns off pins 4 and 5 and pulses pin 6 for 300 ms. A longer hold also\n"
            "turns off pins 4 and 5. Pins 4 and 5 are interlocked."
            if slug == "mega2560"
            else "The action runs on press. The indicator on pin 13 follows pin 4."
        )
        files["README.md"] = f"""# Labo Smart Home · Core for Arduino {label}

Open this folder in PlatformIO and choose **Build**, or run `platformio run`
with Python 3.11+. The first build downloads the pinned Core library.
Look for `.pio/build/{env}/firmware.hex`. Building leaves boards untouched.

Edit `lsh_devices.toml`. A short press on pin 2 toggles the relay on pin 4.
{actions}
Check all assigned pins and their electrical interfaces before uploading.
Keep this folder, including `lsh_devices.lock.toml` and `src/`. Only `.pio/`
and the generated `include/` directory can be recreated on a clean build.

This project works locally. An optional Bridge must use JSON at 115200 baud,
with room for the name `{controller["name"]}`.
Check the serial port assignment before using the serial monitor.
"""
        write(slug, files)


if __name__ == "__main__":
    with tarfile.open(sys.argv[1], "r:gz") as archive:
        build(archive, Path(sys.argv[2]))

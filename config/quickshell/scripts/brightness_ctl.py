#!/usr/bin/env python3
"""Read or set the physical brightness of one connected DRM output."""

import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

DRM = Path("/sys/class/drm")
BACKLIGHT = Path("/sys/class/backlight")
INTERNAL = ("eDP-", "LVDS-", "DSI-")


def run(*args: str) -> str:
    return subprocess.check_output(args, text=True, timeout=4).strip()


def connected_outputs() -> list[Path]:
    return [p for p in DRM.glob("card[0-9]*-*")
            if (p / "status").read_text().strip() == "connected"]


def internal_panels(connected: list[Path]) -> list[Path]:
    return [p for p in connected if p.name.split("-", 1)[1].startswith(INTERNAL)]


def panel_device(connector: Path, panels: int) -> Path:
    devices = [d for d in BACKLIGHT.iterdir() if not d.name.startswith("ddcci")]
    panel = connector.resolve()
    link = (connector / "backlight").resolve()
    attached = [d for d in devices if panel in d.resolve().parents or link == d.resolve()]
    if len(attached) == 1:
        return attached[0]
    if attached or panels != 1:
        raise ValueError("No unambiguous panel backlight")

    # NVIDIA registers its native backlight under the PCI GPU, while a
    # disconnected GPU can still expose a second, unrelated backlight.
    gpu = (connector / "device/device").resolve()
    native = [d for d in devices if (d / "device").resolve() == gpu]
    if len(native) == 1:
        return native[0]

    # Firmware backlights can live outside the GPU's device tree. Never
    # substitute a backlight that belongs to a different GPU or connector.
    if len(devices) != 1:
        raise ValueError("No unambiguous panel backlight")
    device = devices[0]
    if (device / "device/subsystem").resolve().name == "pci" or any(
        re.fullmatch(r"card\d+-.+", parent.name) for parent in device.resolve().parents
    ):
        raise ValueError("Backlight belongs to another display")
    return device


def nvidia_helper(connector: Path, device: Path) -> Path | None:
    # This TUF's firmware accepts writes even when the panel is driven by
    # NVIDIA. In that mode we must update the GPU and the EC together.
    gpu = (connector / "device/device").resolve()
    if device.name != "nvidia_wmi_ec_backlight" or (gpu / "driver").resolve().name != "nvidia":
        return None
    product = Path("/sys/class/dmi/id/product_name")
    if not product.is_file() or not product.read_text().startswith("ASUS TUF Gaming A16 FA608PP"):
        return None
    if [p.name for p in Path("/proc/driver/nvidia/gpus").iterdir()] != [gpu.name]:
        raise ValueError("Cannot identify a unique NVIDIA GPU")

    # NVKMS is versioned with the loaded driver. Never reuse a binary built
    # against another version or rely on hard-coded ioctl struct layouts.
    version = Path("/sys/module/nvidia/version").read_text().strip()
    source = Path(__file__).with_name("nvidia_backlight.c")
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "tsugumori"
    key = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    helper = cache / f"nvidia-backlight-{version}-{key}"
    if not helper.is_file():
        headers = Path(f"/usr/src/nvidia-{version}/src")
        if not (headers / "nvidia-modeset/interface/nvkms-api.h").is_file():
            raise ValueError("Missing NVIDIA driver sources for " + version)
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as build:
            binary = Path(build) / "panel"
            subprocess.run([
                "cc", "-DNV_LINUX", "-O2", "-I", "common/inc", "-I", "common/sdk/nvidia/inc",
                "-I", "common/unix/common/inc", "-I", "nvidia-modeset/interface",
                str(source.resolve()), "-o", str(binary),
            ], cwd=headers, check=True, timeout=10)
            binary.replace(helper)
    return helper


def panel_brightness(connector: Path, panels: int, percent: int | None = None, step: int = 0) -> int:
    if not shutil.which("brightnessctl"):
        raise ValueError("Missing brightnessctl")
    device = panel_device(connector, panels)
    maximum = int((device / "max_brightness").read_text())
    if maximum < 1:
        raise ValueError("Invalid backlight range")

    # Serialize keys and slider drags, including the read for a relative step.
    with (device / "brightness").open() as level:
        fcntl.flock(level, fcntl.LOCK_EX)
        helper = nvidia_helper(connector, device) if panels == 1 else None
        previous = int(level.read())
        current = int(run(str(helper))) if helper else round(100 * previous / maximum)
        if not 0 <= previous <= maximum or not 0 <= current <= 100:
            raise ValueError("Invalid panel brightness")
        if step:
            percent = max(1, min(100, current + step))
        if percent is None:
            return current

        raw = max(1, round(maximum * percent / 100))
        # A 5% key press can round back to the same level on coarse panels.
        if step and not helper and raw == previous:
            raw = min(maximum, max(1, previous + (1 if step > 0 else -1)))

        if helper:
            run(str(helper), str(percent))
        try:
            run("brightnessctl", "--class=backlight", f"--device={device.name}",
                "--quiet", "set", str(raw))
            level.seek(0)
            applied = int(level.read())
            if not 0 <= applied <= maximum or (helper and applied != raw):
                raise OSError("Panel backlight did not accept the requested level")
        except (OSError, subprocess.SubprocessError):
            if helper and current > 0:
                run(str(helper), str(current))
            raise
        return round(100 * applied / maximum)


def step_panel(increase: bool) -> None:
    panels = internal_panels(connected_outputs())
    if len(panels) != 1:
        raise ValueError("No unique internal display")
    panel_brightness(panels[0], 1, step=5 if increase else -5)


def ddc_target(connector: Path, connected: list[Path]) -> tuple[str, str]:
    bus = re.fullmatch(r"i2c-(\d+)", (connector / "ddc").resolve().name)
    if bus:
        return "--bus", bus[1]

    # Some GPU drivers expose the EDID without a DDC bus link. Never guess
    # a display index, especially when identical monitors share a base block.
    edid = (connector / "edid").read_bytes()[:128]
    if len(edid) != 128 or any((other / "edid").read_bytes()[:128] == edid
                              for other in connected if other != connector):
        raise ValueError("No unique display EDID")
    return "--edid", edid.hex()


def brightness(monitor: str, percent: int | None = None) -> int:
    if percent is not None and not 1 <= percent <= 100:
        raise ValueError("Brightness must be between 1 and 100")

    connected = connected_outputs()
    matches = [p for p in connected if p.name.split("-", 1)[1] == monitor]
    if len(matches) != 1:
        raise ValueError("No unique connected output")

    connector = matches[0]
    if monitor.startswith(INTERNAL):
        return panel_brightness(connector, len(internal_panels(connected)), percent)

    target = ddc_target(connector, connected)
    result = run("ddcutil", *target, "--terse", "getvcp", "10")
    match = re.fullmatch(r"VCP\s+10\s+C\s+(\d+)\s+(\d+)", result.strip())
    if not match:
        raise ValueError("Monitor does not report continuous brightness")
    current, maximum = map(int, match.groups())
    if not 0 <= current <= maximum or maximum < 1:
        raise ValueError("Invalid monitor brightness range")
    if percent is not None:
        current = max(1, round(maximum * percent / 100))
        # setvcp verifies the write by default.
        run("ddcutil", *target, "setvcp", "10", str(current))
    return round(100 * current / maximum)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 2 and sys.argv[1] in ("--up", "--down"):
            step_panel(sys.argv[1] == "--up")
        elif len(sys.argv) in (2, 3):
            print(brightness(sys.argv[1], int(sys.argv[2]) if len(sys.argv) == 3 else None))
        else:
            sys.exit("Usage: brightness_ctl.py MONITOR [PERCENT] | --up | --down")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))

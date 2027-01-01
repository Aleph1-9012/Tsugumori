#!/usr/bin/env python3
"""Control one display's backlight, DDC brightness or Wayland gamma ramp."""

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
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "tsugumori/brightness"


class DisplayChanged(ValueError):
    """A stale request must be discarded, even when GPU fallback is available."""


def run(*args: str) -> str:
    return subprocess.check_output(args, text=True, timeout=4).strip()


def connected_outputs() -> list[Path]:
    return [p for p in DRM.glob("card[0-9]*-*")
            if (p / "status").read_text().strip() == "connected"]


def internal_panels(connected: list[Path]) -> list[Path]:
    return [p for p in connected if p.name.split("-", 1)[1].startswith(INTERNAL)]


def output_for(monitor: str, connected: list[Path]) -> Path:
    matches = [p for p in connected if p.name.split("-", 1)[1] == monitor]
    if len(matches) != 1:
        raise DisplayChanged("No unique connected output")
    return matches[0]


def gpu_preference(connector: Path) -> Path | None:
    # Store the choice locally by display identity, never by a transient bus number.
    edid = connector / "edid"
    if not edid.is_file():
        return None
    block = edid.read_bytes()[:128]
    if len(block) != 128:
        return None
    return STATE / (hashlib.sha256(block).hexdigest() + ".gpu")


def use_gpu(monitor: str, enabled: bool) -> None:
    connector = output_for(monitor, connected_outputs())
    path = gpu_preference(connector)
    if monitor.startswith(INTERNAL) or path is None:
        raise ValueError("Expected an external display with a readable EDID")
    if enabled:
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600)
    else:
        path.unlink(missing_ok=True)


def build_helper(filename: str, name: str, *flags: str, cwd: Path | None = None) -> Path:
    source = Path(__file__).with_name(filename).resolve()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache").resolve() / "tsugumori"
    key = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    helper = cache / f"{name}-{key}"
    if helper.is_file():
        return helper

    # Multiple displays can request the same helper on first use.
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as build:
        binary = Path(build) / name
        subprocess.run(["cc", "-O2", str(source), *flags, "-o", str(binary)],
                       cwd=cwd, check=True, timeout=15)
        binary.replace(helper)
    return helper


def gamma_client(monitor: str) -> None:
    output_for(monitor, connected_outputs())
    if monitor.startswith(INTERNAL):
        raise ValueError("Expected an external display")
    helper = build_helper("output_gamma.c", "output-gamma", "-lwayland-client", "-lm")
    os.execl(helper, str(helper), monitor)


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
    return build_helper(
        "nvidia_backlight.c", f"nvidia-backlight-{version}", "-DNV_LINUX",
        "-I", "common/inc", "-I", "common/sdk/nvidia/inc", "-I", "common/unix/common/inc",
        "-I", "nvidia-modeset/interface", cwd=Path(f"/usr/src/nvidia-{version}/src"),
    )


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


def read_ddc(target: tuple[str, str]) -> tuple[int, int]:
    result = run("ddcutil", *target, "--terse", "getvcp", "10")
    match = re.fullmatch(r"VCP\s+10\s+C\s+(\d+)\s+(\d+)", result.strip())
    if not match:
        raise ValueError("Monitor does not report continuous brightness")
    current, maximum = map(int, match.groups())
    if not 0 <= current <= maximum or maximum < 1:
        raise ValueError("Invalid monitor brightness range")
    return current, maximum


def brightness(monitor: str, percent: int | None = None) -> int:
    if percent is not None and not 1 <= percent <= 100:
        raise ValueError("Brightness must be between 1 and 100")

    connected = connected_outputs()
    connector = output_for(monitor, connected)
    if monitor.startswith(INTERNAL):
        return panel_brightness(connector, len(internal_panels(connected)), percent)

    preference = gpu_preference(connector)
    if preference and preference.is_file():
        raise ValueError("GPU brightness selected for this display")
    target = ddc_target(connector, connected)

    def confirm_target() -> None:
        # A slow DDC query can outlive a hotplug or a dock changing buses.
        try:
            outputs = connected_outputs()
            active = output_for(monitor, outputs)
            if (active == connector and gpu_preference(active) == preference
                    and ddc_target(active, outputs) == target):
                return
        except (ValueError, OSError) as error:
            raise DisplayChanged("Cannot confirm the original display") from error
        raise DisplayChanged("Display changed during brightness request")

    try:
        current, maximum = read_ddc(target)
        if percent is not None:
            requested = max(1, round(maximum * percent / 100))
            if requested != current:
                confirm_target()
                run("ddcutil", *target, "setvcp", "10", str(requested))
                current = requested
    except DisplayChanged:
        raise
    except (OSError, ValueError, subprocess.SubprocessError):
        # Only allow GPU fallback if the original display is still there.
        confirm_target()
        raise
    return round(100 * current / maximum)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 2 and sys.argv[1] in ("--up", "--down"):
            step_panel(sys.argv[1] == "--up")
        elif len(sys.argv) == 3 and sys.argv[1] == "--gamma":
            gamma_client(sys.argv[2])
        elif len(sys.argv) == 3 and sys.argv[1] in ("--prefer-gpu", "--auto"):
            use_gpu(sys.argv[2], sys.argv[1] == "--prefer-gpu")
        elif len(sys.argv) in (2, 3):
            print(brightness(sys.argv[1], int(sys.argv[2]) if len(sys.argv) == 3 else None))
        else:
            sys.exit("Usage: brightness_ctl.py MONITOR [PERCENT] | --up | --down | "
                     "(--prefer-gpu|--auto|--gamma) MONITOR")
    except DisplayChanged as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))

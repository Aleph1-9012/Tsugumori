# Desktop design and runtime notes

## Terminal and widgets

The terminal uses the R2-A header, a glyph illustration, bold 704 badge, and
SID0NIA band, separated from the first prompt by one blank line. Kitty uses
JetBrains Mono with a block cursor. The P4 Bash prompt places the current
directory beside a thin divider, with red brackets around the Git branch at
the right. The brackets remain empty outside Git repositories. A red corner
marks the command line below; failed commands also show their exit status.
The welcome script uses Kitty's text-sizing protocol where available and
normal text elsewhere. Neither script prints into pipes or logs, and the
prompt hook runs only in interactive shells.

Fastfetch uses a compact glyph beside native system and hardware readings.
btop uses charcoal frames, red activity and selection, square corners, and a
SID0NIA clock label. Its CPU, memory, network, and process panels remain native.

Player, Quick Notes, Clipboard, and Quickshare share the red illustrated
curtain. The player's opening and closing timing is 25% longer. Quick Notes
has a COPY/COPIED button beside its save status, sized to match the new-note
button, and copies only the body. Clipboard keeps the grid inside its content area, leaves its header
and footer plain, and stops keyboard selection at the list boundaries.

The application menu has a redesigned header, search field, selection markers,
and animated footer buttons. IBM Plex Mono is bundled for the menu and Waybar.
Share Tech Mono remains bundled as an optional font. Font licenses stay beside
their respective font files.

The menu shares a cached application catalog across monitors and pauses its clock
while closed. A GIO monitor invalidates the catalog when application files change;
it refreshes while the menu is open or on the next opening. User desktop entries
override system entries, including hidden apps.
GIO reads and launches desktop files, including their working directory,
activation settings, and quoted arguments. Terminal applications open in
Kitty through a private launcher adapter.

Kitty windows share a process. The player limits artwork decoding, releases its
artwork component after closing, and scans local music when the track drawer
opens. These changes reduce background work without changing the layout.
Small browser thumbnails retain the same centred crop as larger artwork.
Darker glyphs have higher opacity so artwork is easier to see before hovering;
the hover colour reveal keeps the artwork's colours.
Media state, MPRIS integration, and local mpv playback live in
`config/quickshell/services/PlayerService.qml`; `shell.qml` owns the windows
and visibility controls. This separation keeps the existing player visuals.

The B2 Control Center uses separate components, summary cards, remembered
submenus, and queued slider writes. Bluetooth status and audio controls use native
Quickshell services instead of polling commands. Detail-list refreshes are batched
and run only for the relevant view on the active monitor.
Wi-Fi discovery still polls while the Control Center is open.

`scripts/brightness_ctl.py` matches the active DRM connector to a panel
backlight or an external monitor. It uses `brightnessctl` for the panel and
`ddcutil` for the monitor's DDC/CI brightness control (VCP 0x10). It reads
the hardware level directly. Each connected display has an independent
request queue in `services/BrightnessOutput.qml`.

When DDC/CI is unavailable, `scripts/output_gamma.c` uses Wayland's
`zwlr_gamma_control_v1` for that external output. It runs only while
dimmed and releases its color table when the slider reaches 100%. Other
clients using the same output's gamma table can prevent GPU control.
The helper builds in the user cache. An explicit GPU preference lives in
the user's state directory under `tsugumori/brightness`, keyed by the
display's EDID. Monitors with identical EDIDs share this preference but
retain separate live levels. See [controls](controls.md) for setup.

On the ASUS TUF Gaming A16 FA608PP, the firmware can accept brightness
changes while the NVIDIA GPU drives the panel at a different level. When
only the WMI backlight is available in that mode, the slider and brightness
keys set both controls together. The first use builds `nvidia_backlight.c`
in the user cache with `cc` and the running driver's matching headers from
`nvidia-open-dkms`. A driver or source change triggers a fresh build.
The helper uses the normal backlight interface when the integrated GPU
drives the display or a native panel backlight is available.

Volume and mute are available in the Control Center and through the volume
keys. There is no separate left-edge volume popup or hover area.

Quickshare uses a charcoal, light, and red glyph-style QR image. Tests check
module centres and protected QR regions. These checks do not replace scanning
the displayed result with a phone.
Tunnel mode binds its local HTTP server to loopback, while LAN mode listens
on the network interfaces. Both modes use a random 256-bit bearer token.
Downloads require the generated token-and-filename URL path; putting a token
in another path or query does not authorize a download. The shared URL remains
usable by anyone who has it while the transfer session is active.

## Native lock and wallpaper picker

The lock replaces the old video wave with native Phase drawing. It has the K
glyph's stronger red typing response, a panel scaled to 132.25% of its original
size with a small-screen fit guard, and four animated corners. The username, clock, date, and password field use the approved layout.
Compact restart and shutdown buttons sit at the panel's bottom right and act on
a single press. Power requests do not release the compositor lock.
Opening takes 1450 ms and closing takes 950 ms. The animation targets 60 fps;
offscreen tests do not measure frame rate on a real GPU.

The lock retains WlSessionLock, PAM authentication, and the supervised Hyprlock
fallback. The visual tests do not authenticate against a real session. The
wallpaper picker shares the visual components only, including the Phase motion
and live corners. It can reverse an early close request and applies a selected
wallpaper after closing. Preview cards fill their image area without letterbox
padding and show the filename beside the red counter. The dark apply panel
uses the menu's bracketed buttons; wallpaper files remain unchanged.

GPU drawing uses the compiled shaders in
`config/quickshell/widgets/lockscreen/shaders/`. The source and build script
ship beside them. A CPU drawing fallback remains for software-rendered Qt.
`wave-check.sh` keeps its existing startup entry-point name but now checks
native assets. It does not generate videos at login.

The old MP4s, their frame image, unused decorative components, and retired
Waybar Pomodoro scripts are removed from the installed config. Their previous
versions are recoverable from Git history.

## Upgrades

The package list installs Nautilus and a GTK file picker instead of Yazi.
Re-running the installer keeps the Files button and Quickshare on these
defaults. It does not create web-app shortcuts or replace launcher overrides
in `~/.local/share/applications/`.

The installer preserves the user's `hypr/user.lua` and Quickshell
`Settings.qml`. On an existing installation, review the latter if the curtain
is still white: the new default is `curtainColor: "#cc1515"`. Do not replace
personal monitor or scaling settings just to update the colour.

Optional Fish support installs only its managed `fish/conf.d/tsugumori.fish`
fragment under the selected config directory. Existing `fish/config.fish`
and `fish/config.fish.local` remain untouched, and the login shell is unchanged.

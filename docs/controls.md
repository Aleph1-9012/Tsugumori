# Controls and keybindings

## Desktop shortcuts

These are the defaults in
[`config/hypr/hyprland.lua`](../config/hypr/hyprland.lua). Personal bindings in
`hypr/user.lua` can override them. `SUPER` is normally the Windows key.

### Panels and applications

| Shortcut | Action |
|---|---|
| Left `SUPER`, on release | Toggle the application menu |
| `SUPER + Tab` | Toggle the Control Center |
| `SUPER + N` | Open or close quick notes on the focused monitor |
| `SUPER + C` | Open or close clipboard history on the focused monitor |
| `SUPER + L` | Lock the session |
| `SUPER + T` | Open Kitty |
| `SUPER + Return` | Show or hide the player |
| `SUPER + SHIFT + Return` | Move the player above or below application windows |
| `SUPER + M` | Launch Spotify, or toggle its special workspace when already running |
| `SUPER + R` | Restart only the desktop shell |
| `SUPER + P` | Open the wallpaper picker |

The Spotify shortcut requires Spotify to be installed separately.

### Windows and session

| Shortcut | Action |
|---|---|
| `SUPER + Q` | Close the active window |
| `SUPER + F` | Toggle fullscreen |
| `SUPER + D` | Toggle maximized mode |
| `SUPER + V` | Toggle floating mode |
| `SUPER + W` | Use the master layout |
| `SUPER + SHIFT + W` | Use the dwindle layout |
| `SUPER + Escape` | Exit Hyprland immediately, without confirmation |
| `ALT + Tab` | Cycle to the next window |
| `ALT + SHIFT + Tab` | Cycle to the previous window |
| `SUPER + Left`, `Right`, `Up`, `Down` | Focus the window in that direction |
| `SUPER + SHIFT + Left`, `Right`, `Up`, `Down` | Move the active window in that direction |
| `SUPER + left-button drag` | Move the active window with the mouse |
| `SUPER + right-button drag` | Resize the active window with the mouse |

### Workspaces

| Shortcut | Action |
|---|---|
| `ALT + 1` through `9`, or `0` | Switch to workspace 1 through 9, or 10 |
| `SUPER + SHIFT + 1` through `9`, or `0` | Move the active window to workspace 1 through 9, or 10 |
| `SUPER + mouse wheel down` | Switch to the next workspace |
| `SUPER + mouse wheel up` | Switch to the previous workspace |
| `SUPER + S` | Toggle the `magic` special workspace |
| `SUPER + SHIFT + S` | Move the active window to the `magic` special workspace |

### Hardware keys and screenshots

| Shortcut | Action |
|---|---|
| Volume up / down | Change the default audio output volume by 5% |
| Mute | Toggle mute on the default audio output |
| Brightness up / down | Change hardware backlight brightness by 5% |
| `ALT + SHIFT + S` | Select a screenshot region using Hyprshot |
| `Print` | Select a region using grim and slurp; save a timestamped PNG in `~/Screenshots` |

The brightness keys and the Control Center adjust the same laptop backlight.
The slider follows key presses while the Control Center is open.

## Control Center

Open the Control Center with `SUPER + Tab`. Its four areas provide:

- **Connection:** Wi-Fi and Bluetooth
- **Audio and display:** output selection, volume, mute, and per-monitor brightness
- **Quickshare:** send or receive files using HTTP and QR codes
- **Notifications:** history, actions, Do Not Disturb, and Clear All

See the [Quickshare guide](quickshare.md) for transfer steps, limits, and
network-safety information.

Use `W`, `A`, `S`, `D` or the arrow keys to move. Press `Enter` or `Space` to
open the selected item, and press `Esc` to go back or close the menu.

From the center, press a direction to open that side. Inside a panel, use the
same keys to move through its controls.

Choose Brightness to adjust the monitor where the Control Center opened. Drag
or scroll over the slider, or use the left and right keys. The slider reads
the current hardware level on displays with working brightness controls.

For hardware control, enable DDC/CI in the external monitor's menu. If a
monitor rejects brightness commands, its slider switches to **GPU** for
that connection. GPU brightness dims the image on that screen only. It
leaves the physical backlight unchanged. Set the slider to 100% to restore
the original image. Disconnecting the screen or reloading Quickshell also
clears the adjustment.

If brightness commands make a display disconnect, use `hyprctl monitors`
to find its output name. Run the following with your output in place of
`DP-1` to skip DDC/CI for that monitor. Replace `--prefer-gpu` with
`--auto` to retry hardware control. Reconnect the screen or reload
Quickshell after changing the preference.

```sh
python3 "${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/scripts/brightness_ctl.py" --prefer-gpu DP-1
```

Selecting a notification history entry once expands it. Selecting it again
runs the app's default action if it has one and removes the entry; the ×
button removes it without running any action.

## Quick notes

`SUPER + N` opens the standalone drawer on the focused monitor. Pressing it
again closes it. From another monitor it moves the same drawer
there without changing your note. Escape, the top-right × button, or clicking outside
the drawer closes it.

Opening and closing use the shared red illustrated curtain.
The red hover and selection animations inside the note list are independent.

Choose `+ NEW NOTE`, then type a title and body. Rows use `01// title`
numbering. The selected row stays red; choosing another row lets the previous
row's fill retract. Use the separate X to delete a note and `UNDO` to restore
the last deletion. Undo survives closing the drawer, but ends when the shell
restarts.

Edits save automatically. `SAVING` means a write is pending; `SAVED` means the
latest edit has been acknowledged by storage. `SAVE FAILED` keeps your draft
in memory and offers Retry. Wait for `SAVED` before restarting the shell.

The COPY button beside the save status copies only the note body, not its title.

Notes are stored as private, unencrypted text at
`$XDG_DATA_HOME/tsugumori/notes.json`, or
`~/.local/share/tsugumori/notes.json` when that variable is unset. Notes do not
belong to the installed config or the Git repository.

The drawer uses the existing `Settings.scale`. Set
`TSUGUMORI_REDUCED_MOTION=1` in the desktop shell's launch environment to make
the drawer and row/button fill changes immediate. No new Settings fields are
required.

## Clipboard history

`SUPER + C` opens the clipboard drawer on the focused monitor. Press it again
to close, or use it on another monitor to move the drawer there. Escape and
the top-right × button also close it.

Search copied text and links, preview images, or filter to pinned entries.
Use the arrow keys to select an entry and `Ctrl + F` to focus search. Press
`Enter` from the search field or history list, or choose `USE`, to restore
the entry to the clipboard and close the drawer. Paste it in your application
as usual.

Pin entries to keep them out of automatic history cleanup. Delete removes one
entry; Clear removes unpinned history after confirmation. `UNDO` restores
the latest deletion for 30 seconds.

History is stored locally in an unencrypted database at
`$XDG_DATA_HOME/tsugumori/clipboard/history.sqlite3`, or
`~/.local/share/tsugumori/clipboard/history.sqlite3` when that variable is
unset. This data is not part of the configuration or repository.

Set `clipboardDark: true` in `Settings.qml` for the charcoal palette.
The default is the light notification-style palette. Upgrades preserve your
existing Settings file, so add `readonly property bool clipboardDark: false`
if it is missing.

## Lock screen power controls

The bottom-right RESTART and SHUT DOWN buttons act on a single press. A failed
power request leaves the session locked and allows another password attempt.
System permissions determine whether shutdown or restart is available.

## App menu power controls

The app menu's SHUTDOWN and RESTART buttons also act on a single press.

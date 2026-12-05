#!/usr/bin/env bash
# Restart only the desktop-shell Quickshell instance.
# Never signal every `qs` process: the secure lockscreen is a separate instance.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
shell_qml="$config_home/quickshell/shell.qml"

if ! command -v qs >/dev/null 2>&1; then
    printf 'Tsugumori: Quickshell is required.\n' >&2
    exit 127
fi

if [[ ! -r "$shell_qml" ]]; then
    printf 'Tsugumori: missing readable shell: %s\n' "$shell_qml" >&2
    exit 1
fi

# Keep simultaneous Super+R requests from launching two shells on this display.
runtime_dir="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}/tsugumori"
session_key="${HYPRLAND_INSTANCE_SIGNATURE:-${WAYLAND_DISPLAY:-default}}"
install -d -m 700 -- "$runtime_dir"
exec 9>"$runtime_dir/restart-${session_key//[^[:alnum:]._-]/_}.lock"
flock --nonblock --conflict-exit-code 75 9 || {
    status=$?
    [[ $status != 75 ]] || exit 0
    exit "$status"
}

# Select only the desktop config on this display, including any old duplicates.
shell_pids="$(qs list --json --path "$shell_qml" | sed -n 's/^[[:space:]]*"pid": \([0-9][0-9]*\),*$/\1/p')"
while IFS= read -r shell_pid; do
    [[ -n "$shell_pid" ]] || continue
    qs kill --pid "$shell_pid" >/dev/null
    for _ in {1..50}; do
        [[ ! -d "/proc/$shell_pid" ]] && break
        sleep 0.05
    done
    if [[ -d "/proc/$shell_pid" ]]; then
        printf 'Tsugumori: desktop shell PID %s did not exit; restart aborted.\n' "$shell_pid" >&2
        exit 1
    fi
done <<< "$shell_pids"

# Daemon mode returns once the new config is loaded. Only this launcher holds
# the lock through startup; the running desktop must not inherit it.
qs --daemonize --no-duplicate --path "$shell_qml" 9>&-

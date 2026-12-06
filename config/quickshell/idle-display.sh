#!/usr/bin/env bash
# The lock client also listens for these display transitions. Dispatch the
# pair together so a quick wake cannot overtake a delayed second command.
set -eu
case "${1:-}" in
    off)
        exec hyprctl eval 'hl.dispatch(hl.dsp.event("tsugumori-display-off")); hl.dispatch(hl.dsp.dpms({action = "off"}))'
        ;;
    on)
        exec hyprctl eval 'hl.dispatch(hl.dsp.dpms({action = "on"})); hl.dispatch(hl.dsp.event("tsugumori-display-on"))'
        ;;
    *) exit 2 ;;
esac

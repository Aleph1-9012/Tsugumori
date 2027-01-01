#!/usr/bin/env python3
"""Report a recent hyprlock failure for display only. PAM owns the result."""

import os
from pathlib import Path
import pwd
import stat
import subprocess
import sys
import time


def recent_failure(start_ms: int, directory: Path = Path("/run/faillock")) -> bool:
    uid = os.getuid()
    user = pwd.getpwuid(uid).pw_name
    try:
        record = (directory / user).lstat()
    except FileNotFoundError:
        return False

    if (not stat.S_ISREG(record.st_mode) or record.st_uid != uid or not record.st_size
            or record.st_mtime_ns < start_ms * 1_000_000):
        return False

    # Use the system reader instead of depending on the binary tally format.
    rows = subprocess.check_output(
        ["/usr/bin/faillock", "--dir", str(directory), "--user", user],
        text=True, timeout=0.5, stderr=subprocess.DEVNULL,
    )
    # The command reports whole seconds, while the file timestamp above also
    # distinguishes consecutive writes within the same second.
    first = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(start_ms // 1000))
    last = time.strftime("%Y-%m-%d %H:%M:%S")
    for row in rows.splitlines():
        fields = row.split()
        if fields[2:] == ["SVC", "hyprlock", "V"] and first <= " ".join(fields[:2]) <= last:
            return True
    return False


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: lock_feedback.py START_MS")
    try:
        if recent_failure(int(sys.argv[1])):
            print("failed")
    except (OSError, KeyError, ValueError, OverflowError, subprocess.SubprocessError):
        # A missing or unreadable tally just leaves the normal PAM feedback.
        pass

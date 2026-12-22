"""Recognize Linux out-of-memory reports in a qube's Xen console log."""

import os
import re
import time

# Bound work on the GTK thread even if a guest floods its console.
MAX_READ = 256 * 1024
COOLDOWN = 300

# Xen may prepend a date, and a kernel message can follow a login prompt.
_REPORT = re.compile(
    rb"^(?:\[[0-9: -]{19}\] )?(?:[a-zA-Z0-9_-]+ login: )?"
    rb"\[ *[0-9]+\.[0-9]+\] "
    rb"(?:Out of memory: Killed process [0-9]+ "
    rb"|Kernel panic - not syncing: System is deadlocked on memory)",
    re.MULTILINE,
)


class OomMonitor:
    """Follow one console without replaying old incidents at login."""

    def __init__(self, path):
        self.path = path
        self.identity = None
        self.offset = 0
        self.partial = b""
        self.next_alert = 0
        try:
            info = os.stat(path)
        except OSError:
            return
        self.identity = (info.st_dev, info.st_ino)
        self.offset = info.st_size

    def check(self):
        """Return True once for a burst of guest-wide OOM reports."""
        try:
            info = os.stat(self.path)
            identity = (info.st_dev, info.st_ino)
            if self.identity == identity and self.offset == info.st_size:
                return False
            with open(self.path, "rb") as stream:
                info = os.fstat(stream.fileno())
                identity = (info.st_dev, info.st_ino)
                if self.identity != identity or info.st_size < self.offset:
                    self.identity = identity
                    self.offset = 0
                    self.partial = b""
                skip = info.st_size - self.offset > MAX_READ
                if skip:
                    self.offset = info.st_size - MAX_READ
                stream.seek(self.offset)
                data = stream.read(MAX_READ)
                if skip:
                    # The first line may have been cut in the middle.
                    data = data.partition(b"\n")[2]
                else:
                    data = self.partial + data
                self.offset = stream.tell()
        except OSError:
            return False

        lines, _, partial = data.rpartition(b"\n")
        self.partial = partial[:256]
        now = time.monotonic()
        if now < self.next_alert or not _REPORT.search(lines):
            return False
        self.next_alert = now + COOLDOWN
        return True

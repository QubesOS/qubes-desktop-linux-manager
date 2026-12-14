"""Tests for qube console memory alerts."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qui.tray.oom import COOLDOWN, MAX_READ, OomMonitor

STAMP = b"[2026-12-14 03:24:50] "
KILL = b"[   77.798188] Out of memory: Killed process 1143 (python3)\r\n"
PANIC = b"[    2.208817] Kernel panic - not syncing: System is deadlocked on memory\n"


class TestOomMonitor(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "guest-work.log"
        self.monitor = OomMonitor(self.path)

    def append(self, data):
        with self.path.open("ab") as stream:
            stream.write(data)
        return self.monitor.check()

    def test_startup(self):
        """Ignore previous boots but catch a panic in a new write."""
        self.path.write_bytes(STAMP + KILL)
        self.monitor = OomMonitor(self.path)
        self.assertFalse(self.monitor.check())
        self.assertTrue(self.append(STAMP + PANIC))
        self.assertFalse(self.monitor.check())

    def test_split(self):
        """Recognize an HVM login prompt and a split kernel record."""
        self.assertFalse(self.monitor.check())
        self.assertFalse(self.append(STAMP + b"work login: " + KILL[:30]))
        self.assertFalse(self.append(KILL[30:-1]))
        self.assertTrue(self.append(b"\n"))

    def test_other_messages(self):
        """Ignore cgroup kills, quoted messages and invalid console bytes."""
        self.assertFalse(self.append(STAMP + KILL.replace(b"Out", b"Memory cgroup out")))
        self.assertFalse(self.append(b"\xff" + KILL + b"\x1b[31m" + KILL))
        self.assertTrue(self.append(KILL))

    def test_rotation(self):
        """Read a replacement file even if it has the same size."""
        self.assertFalse(self.append(b"x" * len(KILL)))
        self.path.rename(self.path.with_suffix(".old"))
        self.assertTrue(self.append(KILL))

    def test_truncation(self):
        """Discard a partial line when a log shrinks."""
        self.assertFalse(self.append(b"x" * 1024))
        self.path.write_bytes(PANIC)
        self.assertTrue(self.monitor.check())

    def test_flood(self):
        """Skip older output and recover at the next complete line."""
        self.assertFalse(self.append(KILL + b"x" * MAX_READ))
        self.assertTrue(self.append(b"\n" + PANIC))

    def test_cooldown(self):
        """Consume suppressed events without delaying another qube's alert."""
        with patch("qui.tray.oom.time.monotonic", return_value=1) as clock:
            self.assertTrue(self.append(KILL * 2))
            other = OomMonitor(self.path)
            self.assertFalse(self.append(KILL))
            self.assertTrue(other.check())
            clock.return_value += COOLDOWN
            self.assertFalse(self.monitor.check())
            self.assertTrue(self.append(KILL))

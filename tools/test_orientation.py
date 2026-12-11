"""Tests for orientation.py with a fake motion sensor, run on a computer: python3 tools/test_orientation.py"""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import orientation  # noqa: E402

orientation.CHECK_EVERY = 0


class FakeSensor:
    g = 0.96
    broken = False

    def try_lock(self):
        return True

    def unlock(self):
        pass

    def writeto(self, address, data):
        if self.broken:
            raise OSError("no device")

    def writeto_then_readfrom(self, address, out, into):
        if self.broken:
            raise OSError("no device")
        into[:] = struct.pack("<h", int(self.g * 16380))


class Display:
    rotation = None


sensor, display = FakeSensor(), Display()
o = orientation.Orientation("auto", sensor)
assert o.rotation == 180  # how the v4 case stands with FLIP_DISPLAY = "True"
sensor.g = -0.96
o.update(display)
assert display.rotation is None  # one odd reading isn't enough
sensor.g = 0.96
o.update(display)
sensor.g = -0.96
o.update(display)
assert display.rotation is None
o.update(display)
assert display.rotation == 0 and o.rotation == 0
for sensor.g in (0.0, 0.3, -0.3, 0.45):  # lying flat: leave it alone
    for _ in range(5):
        o.update(display)
assert display.rotation == 0
sensor.broken = True
o.update(display)
sensor.broken = False
sensor.g = 1.0
o.update(display)
o.update(display)
assert display.rotation == 180
sensor.broken = True
assert orientation.Orientation("auto", sensor).rotation == 0  # no sensor: carry on without
for setting, rotation in (("True", 180), ("1", 180), ("False", 0), ("", 0), (None, 0)):
    assert orientation.Orientation(setting).rotation == rotation
print("ALL TESTS PASSED")

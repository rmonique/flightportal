"""Tests for orientation.py with a fake motion sensor, run on a computer: python3 tests/test_orientation.py"""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "circuitpy"))
import orientation  # noqa: E402

orientation.CHECK_EVERY = 0


class FakeSensor:
    g = 0.96
    swing = 0.0
    count = 25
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
        if out == b"\x2f":
            into[0] = 0x5F if self.count == 32 else self.count
            return
        assert out == b"\xa8" and len(into) == self.count * 6
        for n in range(self.count):  # shaken on the Z axis, like a real one
            z = self.swing / 2 * (1 if n % 10 < 5 else -1)
            into[n * 6:n * 6 + 6] = struct.pack("<hhh", 0, int(self.g * 8190), int(z * 8190))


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
    sensor = FakeSensor()
    o = orientation.Orientation(setting, sensor)
    assert o.rotation == rotation
    for sensor.g in (-1.0, 1.0):  # set by hand: never turns by itself
        o.update(display)
        o.update(display)
        assert o.rotation == rotation

# Shaken for a few seconds, but not knocked, set down, or turned over
def shaken_after(swings):
    """Checks until it counts as shaken, or None."""
    o = orientation.Orientation("auto", sensor)
    for n, sensor.swing in enumerate(swings):
        o.update(display)
        if o.shaken:
            return n + 1
sensor = FakeSensor()
for sensor.count in (1, 25, 32):  # how full the sensor's memory is
    assert shaken_after([0.07] * 50) is None
sensor.count = 32
# A real shake, as measured in each half second: the biggest swing on any axis, in g
REAL = (0.67, 1.31, 2.25, 4.29, 4.07, 3.97, 2.86, 5.59, 5.76, 5.33, 5.51, 5.01, 3.86, 0.52, 0.29, 0.47, 0.06)
assert shaken_after(REAL) == 6, shaken_after(REAL)
for quiet in ([2.2], [2.2, 2.2], [3, 3, 3, 0, 0, 0], [6, 0.3, 0.1, 0, 0] * 5, [2, 2, 0.5, 0.1, 2, 2, 0.1, 0.1]):
    assert shaken_after(quiet) is None, quiet
print("ALL TESTS PASSED")

"""Keep the picture the right way up, and notice being shaken, using the MatrixPortal's motion
sensor (LIS3DH).

With FLIP_DISPLAY = "auto", the case can stand with its USB-C port on either side and the picture
turns to match, also while it's running. "True" and "False" set it by hand instead.
Shaking the display for a few seconds sets shaken, which code.py uses to open the setup page.
"""
import struct
import time

_ADDRESS = 0x19
_THRESHOLD = 4000  # About 0.5 g. Closer to flat than this, up isn't clear, so leave the picture alone
CHECK_EVERY = 0.5
# Shaking by hand swings the readings by 2 to 6 g, for as long as it lasts. Turning the case over is a
# 2 g swing too, but a short one, and so is a knock. So it takes a big swing in SHAKE_CHECKS checks out
# of SHAKE_OUT_OF in a row. (The sensor's own jolt interrupt missed nearly all of a real shake.)
SHAKE_SWING = 12300  # About 1.5 g between the highest and lowest reading on one axis
_HISTORY = 32        # Readings the sensor remembers, 0.64 s of them, so nothing is missed between checks
SHAKE_CHECKS = 4
SHAKE_OUT_OF = 5
STEADY_CHECKS = 2  # Readings in a row that must agree, so a knock doesn't turn the picture


class Orientation:
    def __init__(self, setting, i2c=None):
        setting = str(setting or "").strip().lower()
        self.rotation = 180 if setting in ("true", "1", "yes", "on") else 0
        self.auto = setting == "auto"
        self.shaken = False
        self._swings = 0  # the last SHAKE_OUT_OF checks, one bit each
        self._agree = 0
        self._next = 0
        self.i2c = None
        try:
            if i2c is None:
                import board
                i2c = board.I2C()
            self.i2c = i2c
            self._history = bytearray(_HISTORY * 6)
            self._command(b"\x20\x47")  # on, 50 readings a second
            self._command(b"\x23\x98")  # +-4 g, high resolution
            self._command(b"\x24\x40")  # remember the latest readings
            self._command(b"\x2e\x00")
            self._command(b"\x2e\x80")
            time.sleep(0.1)
            y, _ = self._read()
            self.rotation = self._wanted(y)
        except (OSError, RuntimeError, ValueError) as e:
            print("No motion sensor:", e)
            self.i2c = None

    def _command(self, data, reply=None):
        while not self.i2c.try_lock():
            time.sleep(0)
        try:
            if reply is None:
                self.i2c.writeto(_ADDRESS, data)
            else:
                self.i2c.writeto_then_readfrom(_ADDRESS, data, reply)
        finally:
            self.i2c.unlock()

    def _read(self):
        """The Y axis, which is up and down in the case, and the biggest recent swing on any axis."""
        count = bytearray(1)
        self._command(b"\x2f", count)
        count = min((count[0] & 0x1F) + (count[0] >> 6 & 1), _HISTORY)  # bit 6: full
        if not count:
            raise OSError("no readings")
        data = memoryview(self._history)[:count * 6]
        self._command(b"\xa8", data)
        swing = 0
        for axis in (0, 2, 4):
            low = high = struct.unpack_from("<h", data, axis)[0]
            for at in range(axis + 6, len(data), 6):
                value = struct.unpack_from("<h", data, at)[0]
                if value < low:
                    low = value
                elif value > high:
                    high = value
            swing = max(swing, high - low)
        return struct.unpack_from("<h", data, len(data) - 4)[0], swing

    def _wanted(self, y):
        if not self.auto or abs(y) < _THRESHOLD:
            return self.rotation
        return 180 if y > 0 else 0

    def update(self, display):
        """Turn the picture if the case has been turned. Cheap enough to call often."""
        now = time.monotonic()
        if self.i2c is None or now < self._next:
            return
        self._next = now + CHECK_EVERY
        try:
            y, swing = self._read()
        except (OSError, RuntimeError):
            return  # try again next time
        self._swings = (self._swings << 1 | (swing > SHAKE_SWING)) & ((1 << SHAKE_OUT_OF) - 1)
        if sum(self._swings >> n & 1 for n in range(SHAKE_OUT_OF)) >= SHAKE_CHECKS:
            self.shaken = True
        wanted = self._wanted(y)
        self._agree = self._agree + 1 if wanted != self.rotation else 0
        if self._agree >= STEADY_CHECKS:
            self._agree = 0
            self.rotation = wanted
            display.rotation = wanted
            print("Turned the picture to", wanted)

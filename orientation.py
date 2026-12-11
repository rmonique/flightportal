"""Keep the picture the right way up, using the MatrixPortal's motion sensor (LIS3DH).

With FLIP_DISPLAY = "auto", the case can stand with its USB-C port on either side and the picture
turns to match, also while it's running. "True" and "False" set it by hand instead.
"""
import struct
import time

_ADDRESS = 0x19
_THRESHOLD = 8000  # About 0.5 g. Closer to flat than this, up isn't clear, so leave the picture alone
CHECK_EVERY = 0.5
STEADY_CHECKS = 2  # Readings in a row that must agree, so a knock doesn't turn the picture


class Orientation:
    def __init__(self, setting, i2c=None):
        setting = str(setting or "").strip().lower()
        self.rotation = 180 if setting in ("true", "1", "yes", "on") else 0
        self.i2c = None
        self._agree = 0
        self._next = 0
        if setting != "auto":
            return
        try:
            if i2c is None:
                import board
                i2c = board.I2C()
            self.i2c = i2c
            self._command(b"\x20\x57")  # on, 100 readings a second
            self._command(b"\x23\x88")  # +-2 g, high resolution
            time.sleep(0.05)
            self.rotation = self._wanted()
        except (OSError, RuntimeError, ValueError) as e:
            print("No motion sensor, so the picture won't turn by itself:", e)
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

    def _wanted(self):
        data = bytearray(2)
        self._command(b"\xaa", data)  # the Y axis, which is up and down in the case
        y = struct.unpack("<h", data)[0]
        if abs(y) < _THRESHOLD:
            return self.rotation
        return 180 if y > 0 else 0

    def update(self, display):
        """Turn the picture if the case has been turned. Cheap enough to call often."""
        now = time.monotonic()
        if self.i2c is None or now < self._next:
            return
        self._next = now + CHECK_EVERY
        try:
            wanted = self._wanted()
        except (OSError, RuntimeError):
            return  # try again next time
        self._agree = self._agree + 1 if wanted != self.rotation else 0
        if self._agree >= STEADY_CHECKS:
            self._agree = 0
            self.rotation = wanted
            display.rotation = wanted
            print("Turned the picture to", wanted)

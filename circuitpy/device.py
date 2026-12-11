"""The board itself: its watchdog, display and motion sensor, and waiting without neglecting any of them."""
import time

import microcontroller
from adafruit_matrixportal.matrix import Matrix
from watchdog import WatchDogMode

import settings
import wifi_store
from orientation import Orientation

# Restarts the board if feed() isn't called for this long, so a hang never lasts
WATCHDOG_SECONDS = 16

_watchdog = microcontroller.watchdog
_watchdog.timeout = WATCHDOG_SECONDS
_watchdog.mode = WatchDogMode.RESET
feed = _watchdog.feed
restart = microcontroller.reset

_orientation = Orientation(settings.FLIP_DISPLAY)
# Only the display is needed, so this uses Matrix rather than the full MatrixPortal helper, which also
# sets up its own network stack and Adafruit IO client (costs RAM)
display = Matrix(width=64, height=32, bit_depth=2, rotation=_orientation.rotation).display


def open_setup(reason):
    """Restart into the phone setup page. reason is one of wifi_store's SETUP_ values."""
    wifi_store.request_setup(reason)
    restart()


def check_motion():
    """Turn the picture if the case was turned, and open the setup page if it's being shaken."""
    _orientation.update(display)
    if _orientation.shaken:
        print("Shaken, opening the setup page")
        open_setup(wifi_store.SETUP_CHANGE)


def pause(seconds):
    """Sleep, however long, feeding the watchdog and checking for motion twice a second."""
    end = time.monotonic() + seconds
    while True:
        feed()
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        check_motion()
        time.sleep(min(remaining, 0.5))

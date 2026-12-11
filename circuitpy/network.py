"""Getting online, staying online, and fetching things."""
import adafruit_requests
import board
import busio
import neopixel
from adafruit_esp32spi import adafruit_esp32spi
from adafruit_esp32spi.adafruit_esp32spi_wifimanager import WiFiManager
from digitalio import DigitalInOut

import device
import settings
import wifi_store

# Tries at joining each WiFi network (about 12s each) before opening the phone setup page
WIFI_ATTEMPTS = 5
# Seconds to wait on a request. Must stay well under the watchdog, or a slow server restarts the board.
REQUEST_TIMEOUT = 10
# What a request can raise when the network, the server or the memory isn't up to it
ERRORS = (RuntimeError, OSError, TimeoutError, MemoryError, adafruit_requests.OutOfRetries)

_esp = adafruit_esp32spi.ESP_SPIcontrol(
    busio.SPI(board.SCK, board.MOSI, board.MISO),
    DigitalInOut(board.ESP_CS), DigitalInOut(board.ESP_BUSY), DigitalInOut(board.ESP_RESET))
_status_light = neopixel.NeoPixel(board.NEOPIXEL, 1, brightness=0.2)
_status_light.fill(0)
_wifi = WiFiManager(_esp, "", "", status_pixel=_status_light if settings.STATUS_LEDS else None)
try:
    print("ESP32 firmware:", _esp.firmware_version)
except Exception as e:
    print("Could not read ESP32 firmware version:", e)


def _join():
    """Join one of the known networks. If none works, restart into the phone setup page (wifi_setup.py),
    which itself goes back to trying these networks if nobody uses it."""
    for attempt in range(1, WIFI_ATTEMPTS + 1):
        for ssid, password in settings.WIFI_NETWORKS:
            print("Connect attempt", attempt, "of", WIFI_ATTEMPTS)
            device.feed()
            try:
                _wifi.pixel_status((100, 0, 0))
                _esp.reset()
                device.pause(1)  # let the ESP32 finish booting, or the first connect tends to fail
                _esp.connect_AP(ssid, password, timeout_s=10)
                _wifi.pixel_status((0, 100, 0))
                print("Successfully connected.")
                device.feed()
                return
            except (OSError, TimeoutError, RuntimeError) as e:
                print("Failed to connect:", e.__class__.__name__, e)
    print("Couldn't join any network, opening the setup page")
    device.open_setup(wifi_store.SETUP_FAILED)


# WiFiManager calls this before a request if the connection has dropped. Its own version retries forever
# without feeding the watchdog, so a wrong password made the board restart over and over.
_wifi.connect = _join


def connect():
    """Make sure we're online. Worth calling after a request fails."""
    print("Check and reconnect WiFi")
    try:
        if _esp.status == adafruit_esp32spi.WL_CONNECTED:
            print("Already connected.")
            return
    except (TimeoutError, OSError) as e:
        print("ESP32 not responding to status check:", e.__class__.__name__, e)
    _join()


def get(url, headers=None):
    """The response to a request, which the caller must close. Raises one of ERRORS if there isn't one."""
    device.feed()
    return _wifi.get(url, headers=headers or {"Accept": "application/json"}, timeout=REQUEST_TIMEOUT)


def get_json(url):
    """The JSON at a URL, or None if the server says there's no such thing. Raises ERRORS or ValueError."""
    response = get(url)
    try:
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise RuntimeError("HTTP status " + str(response.status_code))
        return response.json()
    finally:
        response.close()
        device.feed()


def get_header(response, name):
    """A header's value, whatever its capitalisation, or None."""
    for key, value in response.headers.items():
        if key.lower() == name.lower():
            return value
    return None


def print_body_preview(response):
    """Print the start of a response. Useful to spot a block page instead of JSON."""
    try:
        for chunk in response.iter_content(chunk_size=160):
            print("Body preview:", bytes(chunk).decode("utf-8", "replace"))
            break
    except Exception as e:
        print("Could not read body:", e)

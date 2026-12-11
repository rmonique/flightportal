# Flight Portal

Shows the planes flying overhead on a 64x32 LED matrix: flight number, route and aircraft, with airline and airport names scrolling past. When the sky is empty it's a clock, with the temperature, a count of today's planes, and decorations for the holidays.

It runs on an Adafruit MatrixPortal M4. WiFi and location are set from a phone, so it can be given to someone who has never seen a line of code.

![The case from the back](case/previews/back.png)

This is a fork of [smartbutnot/flightportal](https://github.com/smartbutnot/flightportal), which has photos and a video of the original. Flights come from FlightRadar24's website rather than an official API, so that part may break at any time.

- [Parts](#parts) and [building the case](#building-the-case)
- [Installing the software](#installing-the-software)
- [Setting it up from a phone](#setting-it-up-from-a-phone) and [giving one away](#giving-one-away)
- [Settings](#settings)
- [Working on the code](#working-on-the-code)

## Parts

| Qty | Part | For |
|---|---|---|
| 1 | [MatrixPortal M4](https://www.adafruit.com/product/4745) | |
| 1 | 64x32 RGB LED matrix, 4 mm pitch (P4), such as [Adafruit 2278](https://www.adafruit.com/product/2278) | |
| 1 | [Black LED diffusion acrylic](https://www.adafruit.com/product/4749), 10.2 x 5.1 inches | |
| 1 | [Panel-mount USB-C cable, Adafruit 4218](https://www.adafruit.com/product/4218) | Power socket in the end of the case |
| 1 | 16-pin (2x8, 2.54 mm) IDC male-to-female extension ribbon, 6 to 8 inches | Panel to MatrixPortal |
| 5 | M3x40 screws, pan or socket head | Cover to panel |
| 8 | M3x10 countersunk screws, metric with 90° heads (US ones are 82°) | Case to cover, through the sides |
| 2 | M3x6 pan head screws, metal | Panel power leads to MatrixPortal |
| 2 | Small zip ties | Cable slack |
| 1 | 5 V USB-C power supply, 3 A | A laptop port can't power a bright screen |

The panel's own power cable is used, but not its ribbon. A normal ribbon with a joiner made from header strips doesn't work: it mirrors the pins, so the panel stays dark.

You don't need this case. The [original one](https://www.thingiverse.com/thing:5701517) plugs the MatrixPortal straight into the back of the panel.

## Building the case

It's 267.5 x 137.9 x 59.8 mm, in two parts: a shell that holds the diffuser behind a lip, and a back cover that holds everything else. It's a remix of [this one by tip2tail](https://www.thingiverse.com/thing:5793070) (CC-BY).

**Print it** from the files in [`case/`](case/). The units are millimetres.

- **FDM in PETG:** the two files ending in `_FDM`. Print the shell front face down and the cover outside face down, with no supports, layers of 0.2 mm or finer, and 5 or more perimeters so the walls are solid. PLA is a poorer choice, as the clips have to flex and the panel gets warm.
- **MJF in PA12 nylon:** the other two. It's a nicer finish, but costs a lot more.

**Put it together:**

1. Install the software and try it with everything connected on the table first.
2. Lay the shell on its face. Drop in the diffuser, then the panel. The diffuser has 0.2 mm to spare on each side, so it may need a little sanding.
3. Push the USB-C socket through the end wall and tighten its nut inside. It has to go in after the panel.
4. On the cover, sit the panel's power leads on the MatrixPortal's two posts, red on 5V, with the wires pointing off the end of the board. Press the board into its two clips. From outside, fit the two M3x6 screws through the leads into the posts.
5. Plug the extension ribbon's female end into the panel's **input** header, and the MatrixPortal onto the male end. The board has no key, so it fits both ways round but only works one way: the notch in the ribbon's shroud goes on the same side as the notch would be if you plugged the board straight onto the panel.
6. Plug in the USB-C cable and zip-tie the slack to the cover.
7. Lower the cover in. Fit the five M3x40 screws through it into the panel, then the eight M3x10 screws through the sides. Those cut their own thread in the plastic, so stop when they're snug.

![Inside of the cover, with the MatrixPortal and its plug](case/previews/board_mount.png)

To fit another panel or printer, change the measurements at the top of `build_case.py`, then rebuild with [uv](https://docs.astral.sh/uv/):

```
uv run case/build_case.py case          # MJF version
uv run case/build_case.py case --fdm    # FDM version
uv run case/render_previews.py          # redraw the pictures
```

## Installing the software

1. [Install CircuitPython](https://learn.adafruit.com/adafruit-matrixportal-m4/install-circuitpython) on the MatrixPortal. It then shows up as a drive called `CIRCUITPY`.
2. Copy everything in [`circuitpy/`](circuitpy/) onto it.
3. Install the libraries with [circup](https://github.com/adafruit/circup):

   ```
   uvx circup install adafruit_matrixportal adafruit_esp32spi adafruit_requests adafruit_display_text neopixel
   ```

4. Check the version of the WiFi chip's firmware, which the board prints as it starts (see [Debugging](#debugging)). Use version 3: phone setup is only tested with it, and older ones often fail to connect the first time. [Adafruit's guide](https://learn.adafruit.com/upgrading-esp32-firmware) explains how to update it.

The board restarts whenever a file is saved to the drive.

## Setting it up from a phone

A board with no WiFi set starts its own network, and the panel shows what to do:

1. In the phone's WiFi settings, join **FlightWiFi**. It has no password.
2. The setup page opens by itself. If it doesn't, go to `http://192.168.4.1`.
3. Choose your WiFi and type its password. Only 2.4 GHz networks work.
4. Type your ZIP code, or your town with its state or country. Choose how far away to look for planes and which way your window faces.
5. Press Save. The board joins the WiFi, shows the place it found, and starts. The clock's time zone comes from the place too.

To choose exactly which patch of sky to watch, open **[rmonique.github.io/flightportal](https://rmonique.github.io/flightportal/)** on the phone **before** joining FlightWiFi. It finds where you are and shows a box to drag over the map, with the paths planes take to land nearby. Tap Copy, then paste it instead of the ZIP code. Coordinates or a Plus Code from Google Maps work there too.

**To change anything later, shake the display** for about 3 seconds, until it says "WiFi setup". Then join FlightWiFi again.

If the board can't join the WiFi or find the place, setup comes back and says why. After 5 minutes unused it tries the WiFi again, so it recovers by itself from a power cut.

As FlightWiFi has no password, someone nearby with the right tools could read what's typed into the page.

### Giving one away

Your WiFi and home are stored on the board. To clear them:

1. In `settings.toml` on the board, set `CIRCUITPY_WIFI_SSID`, `CIRCUITPY_WIFI_PASSWORD` and `BOUNDS_BOX` to `""`.
2. In the [serial console](#debugging), press Ctrl+C and then any key, and type `import wifi_store; wifi_store.forget_everything()`.

It will start in setup mode for its new owner.

## Settings

These are in `settings.toml` on the board, which explains each one. All are optional.

| Setting | What it does |
|---|---|
| `CIRCUITPY_WIFI_SSID`, `CIRCUITPY_WIFI_PASSWORD` | Your WiFi. One set by phone is tried first. |
| `BOUNDS_BOX` | Where to look: top, bottom, left and right edges in degrees. A place set by phone is used instead. |
| `UTC_OFFSET`, `DST_RULE` | Time zone, needed for the clock and night mode. A place set by phone is used instead. |
| `MAX_ALTITUDE` | Ignore flights above this many feet. The lowest one found is shown. |
| `SHOW_CLOCK`, `CLOCK_24H`, `SECONDS_RING` | The clock, and a ring that fills the edge over each minute |
| `SHOW_TEMP`, `TEMP_UNIT`, `SHOW_COUNT` | Temperature (from open-meteo.com) and planes shown today |
| `NIGHT_START`, `NIGHT_END`, `NIGHT_CLOCK` | Hours to stop looking for flights, with a dim clock or a dark screen |
| `THEME` | Colours and decorations: `classic`, `christmas`, `halloween`, `thanksgiving`, `july4`, `newyear`, `valentines`, or `auto` to follow the calendar |
| `FLIP_DISPLAY` | `"True"` turns the picture upside down. `"auto"` follows the motion sensor, so the case can stand either way up. |
| `FLIP_PLANE_DIRECTION` | The little plane flies the way the real one is going, east to the right. Set this if you look south at your display. |
| `STATUS_LEDS` | The light on the board |

## Working on the code

`circuitpy/` is what goes on the board:

| File | What it does |
|---|---|
| `code.py` | Starts everything, then loops: look for a flight, show it, or show the clock |
| `settings.py` | Reads `settings.toml` and what was set by phone |
| `device.py` | The display, motion sensor and watchdog |
| `network.py` | WiFi and requests |
| `flights.py`, `json_filter.py` | Finds flights, and picks out the few details that fit in memory |
| `screen.py`, `idle.py` | What's on the display with and without a flight |
| `now.py`, `clock.py` | Time, temperature and planes counted today |
| `themes.py` | Colours, decorations and the dates `auto` uses |
| `orientation.py` | Notices the case being turned or shaken |
| `wifi_setup.py` | The phone setup page |
| `wifi_store.py`, `place.py` | Remember what was set there, and look up places |
| `ICAO.csv` | Friendly names for aircraft codes. Add a line for any that are missing. |

Memory is the main limit. The board has 192 KB, and needs some free in one piece for each request, so watch the `mem_free` it prints after adding something.

`docs/` is the map page, which GitHub Pages serves from `main`. `python3 tools/build_runways.py` updates its runways from [OurAirports](https://ourairports.com/data/). A fork with its own copy of the page should change `MAP_PAGE` in `wifi_setup.py`.

The tests run on a computer, without the board:

```
for t in tests/test_*.py; do python3 $t; done
```

### Debugging

The board prints what it's doing over USB: each search, errors, and why it last restarted. On a Mac, read it with `screen /dev/cu.usbmodem* 115200` (Ctrl+A then K to leave). On Windows, find the COM port in Device Manager and use PuTTY at 115200 baud.

To log for days, with a warning if the board goes quiet:

```
uv run tools/serial_logger.py logs
```

If the board is stuck with no `CIRCUITPY` drive, double-tap its reset button and [reinstall CircuitPython](https://learn.adafruit.com/adafruit-matrixportal-m4/install-circuitpython). Back up `settings.toml` when you can, as the drive may come back empty.

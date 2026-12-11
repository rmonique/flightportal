"""What shows when no flight is overhead: the clock, date, temperature and plane count, with snow or
confetti drifting behind and an optional ring that fills over each minute. At night, just a dim clock."""
import random
import time

import displayio
import terminalio
from adafruit_display_text.label import Label

import clock
import now
import screen
import settings
from device import check_motion, display, feed

# Text rows, as the y of the time and date. They move down when there's a count or temperature above.
# The outermost pixels are left clear for the ring.
TOP_Y = 5
CLOCK_Y = (10, 23)
CLOCK_Y_BELOW_TOP = (15, 25)

_group = displayio.Group()
_blank = displayio.Group()
_theme = {}
_shown = None  # what the text was last drawn for


def _add(item):
    _group.append(item)
    return item


# ---- Seconds ring ----
# The edge fills clockwise from top centre over each minute, with a brighter head at the current second
_RING_LENGTH = 2 * (display.width + display.height) - 4
_RING_STRIPE = 4  # pixels
_HEAD = 1
_ring_bitmap = displayio.Bitmap(display.width, display.height, 4)
_ring_palette = displayio.Palette(4)
_ring_palette.make_transparent(0)
_ring = _add(displayio.TileGrid(_ring_bitmap, pixel_shader=_ring_palette))
_ring_at = -1


def _ring_xy(i):
    """The pixel i places clockwise from top centre."""
    width, height = display.width, display.height
    i = (i + width // 2) % _RING_LENGTH
    if i < width:
        return i, 0
    i -= width
    if i < height - 1:
        return width - 1, i + 1
    i -= height - 1
    if i < width - 1:
        return width - 2 - i, height - 1
    return 0, height - 2 - (i - (width - 1))


def _update_ring():
    global _ring_at
    at = now.ns_into_minute() * _RING_LENGTH // 60000000000
    if at == _ring_at:
        return
    if _ring_at < 0 or at < _ring_at:  # first time, or a new minute: start again from the top
        _ring_bitmap.fill(0)
        _ring_at = 0
    for i in range(_ring_at, at):
        _ring_bitmap[_ring_xy(i)] = 2 + i // _RING_STRIPE % 2
    _ring_bitmap[_ring_xy(at)] = _HEAD
    _ring_at = at


# ---- Particles: snow or confetti ----
_PARTICLE_STEP = 0.25  # seconds
_particle_bitmap = displayio.Bitmap(display.width, display.height, 4)
_particle_palette = displayio.Palette(4)
_particle_palette.make_transparent(0)
_particle_layer = _add(displayio.TileGrid(_particle_bitmap, pixel_shader=_particle_palette))
_particles = []  # [x, y, colour] of each, kept off the ring
_next_particle_step = 0


def _random_x():
    return random.randint(1, display.width - 2)


def _set_particles(config):
    _particle_bitmap.fill(0)
    _particles.clear()
    if config:
        colours = config["colours"]
        for i, colour in enumerate(colours):
            _particle_palette[i + 1] = colour
        for i in range(config["count"]):
            _particles.append([_random_x(), random.randint(1, display.height - 2), 1 + i % len(colours)])


def _update_particles():
    global _next_particle_step
    if time.monotonic() < _next_particle_step:
        return
    _next_particle_step = time.monotonic() + _PARTICLE_STEP
    for p in _particles:
        _particle_bitmap[p[0], p[1]] = 0
        p[0] = min(display.width - 2, max(1, p[0] + random.choice((-1, 0, 0, 1))))  # drift
        p[1] += 1
        if p[1] > display.height - 2:
            p[0], p[1] = _random_x(), 1
        _particle_bitmap[p[0], p[1]] = p[2]


# ---- Text ----
def _add_label(x=0, y=TOP_Y):
    return _add(Label(terminalio.FONT, text="", x=x, y=y))


_time_label = _add_label()
_date_label = _add_label()
_count_label = _add_label()
_icon_bitmap, _icon_palette = screen.make_bitmap((
    "...#...",
    "#..##..",
    "#######",
    "#..##..",
    "...#...",
), {"#": 0})
_icon = _add(displayio.TileGrid(_icon_bitmap, pixel_shader=_icon_palette, y=3))
# The font has no degree sign, so one is drawn between the number and the unit
_number_label = _add_label(x=2)
_degree_bitmap, _degree_palette = screen.make_bitmap(("##", "##"), {"#": 0})
_degree = _add(displayio.TileGrid(_degree_bitmap, pixel_shader=_degree_palette))
_unit_label = _add_label()


def _centre(label, text, y):
    label.text = text
    label.x = max(0, (display.width - label.bounding_box[2]) // 2)
    label.y = y


def _draw_text(t, night, planes, temperature):
    ys = CLOCK_Y_BELOW_TOP if planes or temperature is not None else CLOCK_Y
    _time_label.color = _theme["night" if night else "clock"]
    _centre(_time_label, clock.format_time(t[3], t[4], settings.CLOCK_24H), ys[0])
    _centre(_date_label, "" if night else clock.format_date(t[1], t[2], t[6]), ys[1])

    # Top right, inside the ring: a little plane and today's count
    _icon.hidden = not planes
    _count_label.text = str(planes) if planes else ""
    _count_label.x = display.width - 2 - _count_label.bounding_box[2]
    _icon.x = _count_label.x - _icon_bitmap.width - 2

    # Top left: "46", the degree sign, then "F", each 1 pixel apart. Characters are 6 pixels wide with the
    # last column blank, which gives the gap after the number.
    number = "" if temperature is None else str(temperature)
    _number_label.text = number
    _unit_label.text = settings.TEMP_UNIT if number else ""
    _degree.hidden = not number
    if number:
        _degree.x = _number_label.x + len(number) * 6
        # level with the top of the digits, which start 2 rows into the font's 12-row cell
        _degree.y = _number_label.y + _number_label.bounding_box[1] + 2
        _unit_label.x = _degree.x + _degree_bitmap.width + 1


# ---- All of it ----
def _show(night):
    """Bring the display up to date. True if something on it is moving."""
    global _shown
    t = now.local()
    if t is None or not (settings.NIGHT_CLOCK if night else settings.SHOW_CLOCK):
        if night:
            display.root_group = _blank
        else:
            screen.show_text()
        return False
    planes = now.planes_today() if settings.SHOW_COUNT and not night else 0
    temperature = None if night else now.temperature()
    wanted = (t[:5], night, planes, temperature)
    if wanted != _shown:  # only when something changed, as drawing text uses memory
        _shown = wanted
        _draw_text(t, night, planes, temperature)
    _particle_layer.hidden = night or not _particles
    if not _particle_layer.hidden:
        _update_particles()
    _ring.hidden = night or not settings.SECONDS_RING
    if not _ring.hidden:
        _update_ring()
    display.root_group = _group
    return not (_ring.hidden and _particle_layer.hidden)


def wait(seconds, night=False):
    """Wait with the clock on the display, keeping it up to date."""
    end = time.monotonic() + seconds
    while True:
        feed()
        moving = _show(night)
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        check_motion()
        time.sleep(min(remaining, 0.1 if moving else 0.5))


def apply_theme(theme):
    global _theme, _shown, _ring_at
    _theme = theme
    _shown = None
    _ring_at = -1
    _date_label.color = theme["date"]
    _count_label.color = _icon_palette[1] = theme["count"]
    _number_label.color = _unit_label.color = _degree_palette[1] = theme["temp"]
    _ring_palette[_HEAD] = theme["ring"]
    _ring_palette[2] = theme["ring_fill"]
    _ring_palette[3] = theme["ring_fill"] if theme["ring_fill_2"] is None else theme["ring_fill_2"]
    _set_particles(theme["particles"])

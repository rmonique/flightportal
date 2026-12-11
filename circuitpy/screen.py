"""Showing a flight: three rows of text with the theme's decorations behind, and the little plane that flies past."""
import displayio
import terminalio
from adafruit_display_text.label import Label

import settings
import themes
from device import display, feed, pause

FRAME = 0.04         # seconds per pixel, for scrolling text and the plane
READING_TIME = 3     # seconds between scrolling one row and the next
# 1 px lower than three rows need, so the case's front lip doesn't clip the top one
ROW_Y = (5, 16, 26)


def make_bitmap(rows, colours):
    """A (bitmap, palette) from rows of characters, with the colour of each. Other characters are see-through."""
    chars = list(colours)
    bitmap = displayio.Bitmap(len(rows[0]), len(rows), len(chars) + 1)
    palette = displayio.Palette(len(chars) + 1)
    palette.make_transparent(0)
    for i, ch in enumerate(chars):
        palette[i + 1] = colours[ch]
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in colours:
                bitmap[x, y] = chars.index(ch) + 1
    return bitmap, palette


# ---- Text ----
_group = displayio.Group()
_group.append(displayio.Group())  # the decoration goes here, behind the text
_labels = []
for _y in ROW_Y:
    _label = Label(terminalio.FONT, text="", x=1, y=_y)
    _labels.append(_label)
    _group.append(_label)
display.root_group = _group


def show_text():
    """Put the three rows on the display, in place of the clock or the plane."""
    display.root_group = _group


def message(*rows):
    """Show up to three short rows of plain text."""
    for label, text in zip(_labels, rows + ("", "", "")):
        label.text = text
    show_text()


def clear():
    message()


def scroll(row, text):
    """Scroll some text past on one row (0 to 2), leaving the row empty."""
    label = _labels[row]
    label.x = display.width
    label.text = text
    for x in range(display.width, -label.bounding_box[2] - 1, -1):
        label.x = x
        pause(FRAME)
    label.text = ""
    label.x = 1


def show_flight(rows):
    """Show (short, long) text for each row: all the short ones, then each long one scrolls past in turn."""
    _next_decoration()
    message(*[short for short, _ in rows])
    pause(READING_TIME)
    for i, (short, long) in enumerate(rows):
        scroll(i, long)
        _labels[i].text = short
        pause(READING_TIME)


# ---- The plane ----
_plane_bitmap, _plane_palette = make_bitmap((
    "......#.....",
    ".....##.....",
    "....###.....",
    "...###...#..",
    ".#########..",
    ".#########..",
    "...###...#..",
    "....###.....",
    ".....##.....",
    "......#.....",
), {"#": 0x880000})
_plane = displayio.TileGrid(_plane_bitmap, pixel_shader=_plane_palette, y=10)
_plane_group = displayio.Group()
_plane_group.append(_plane)


def _flies_right(heading):
    """Eastbound flights fly left to right, as on a map, unless FLIP_PLANE_DIRECTION swaps it for a display
    you look south at. Due north, due south or unknown go right to left."""
    if heading is None or heading % 180 == 0:
        return False
    return (heading % 360 < 180) != settings.FLIP_PLANE_DIRECTION


def fly_plane(heading):
    """Fly the plane across the way the real one is going. heading is in degrees, 90 = east, or None."""
    right = _flies_right(heading)
    print("Heading", heading, "- plane flies", "right" if right else "left")
    _plane.flip_x = right  # it's drawn pointing left
    positions = range(-_plane_bitmap.width, display.width)
    _plane.x = positions[0 if right else -1]
    display.root_group = _plane_group
    for x in positions if right else reversed(positions):
        _plane.x = x
        pause(FRAME)


# ---- Theme ----
_decorations = []  # a group for each, which take turns: every new flight gets the next one
_decoration = -1


def _next_decoration():
    global _decoration
    if _decorations:
        _decoration = (_decoration + 1) % len(_decorations)
        _group[0] = _decorations[_decoration]


def _make_decoration(name):
    group = displayio.Group()
    for rows, colours, placements in themes.ACCENTS[name]:
        bitmap, palette = make_bitmap(rows, colours)
        for x, y, flip in placements:
            if x < 0:
                x += display.width - bitmap.width + 1
            if y is None:
                y = (display.height - bitmap.height) // 2
            elif y < 0:
                y += display.height - bitmap.height + 1
            tile = displayio.TileGrid(bitmap, pixel_shader=palette, x=x, y=y)
            tile.flip_y = flip  # not accepted as a constructor argument
            group.append(tile)
    return group


def apply_theme(theme):
    global _decoration
    for label, key in zip(_labels, ("row1", "row2", "row3")):
        label.color = theme[key]
    _plane_palette[1] = theme["plane"]
    # Let go of the old theme's decorations before making the new ones
    _group[0] = displayio.Group()
    _decorations.clear()
    for name in theme["accent"]:
        _decorations.append(_make_decoration(name))
    _decoration = -1
    feed()

"""WiFi details saved from the phone setup page (see wifi_setup.py).

They live in the board's non-volatile memory rather than settings.toml, because the board can't
write to its own CIRCUITPY drive while USB is allowed to. Layout, from byte 64 of microcontroller.nvm
(code.py keeps its plane counter in bytes 0-5):
  3 bytes magic, 1 byte start-setup flag, 1 byte name length, 1 byte password length, name, password
"""
_MAGIC = b"FP1"
_HEADER = 6
_START = 64
_FLAG = _START + 3
_NAME = _START + _HEADER

# Values of the start-setup flag
SETUP_NO = 0
SETUP_FAILED = 1   # couldn't join any known network
SETUP_NO_WIFI = 2  # no network has been set yet
SETUP_CHANGE = 3   # asked for, by shaking the display
SETUP_PLACE = 4    # no place set, or it couldn't be found


def _nvm():
    import microcontroller
    return microcontroller.nvm


def load(nvm=None):
    """The saved (name, password), or None."""
    nvm = _nvm() if nvm is None else nvm
    head = bytes(nvm[_START:_NAME])
    if head[:3] != _MAGIC or not 0 < head[4] <= 32 or head[5] > 63:
        return None
    end = _NAME + head[4]
    try:
        return (str(bytes(nvm[_NAME:end]), "utf-8"), str(bytes(nvm[end:end + head[5]]), "utf-8"))
    except UnicodeError:
        return None


def _write(nvm, flag, ssid, password):
    data = _MAGIC + bytes((flag, len(ssid), len(password))) + ssid + password
    nvm[_START:_START + len(data)] = data


def save(ssid, password, nvm=None):
    nvm = _nvm() if nvm is None else nvm
    clear(nvm)  # so no part of a longer old password is left behind
    _write(nvm, SETUP_NO, ssid.encode("utf-8"), password.encode("utf-8"))


def clear(nvm=None):
    """Forget the saved network."""
    nvm = _nvm() if nvm is None else nvm
    nvm[_START:_NAME + 32 + 63] = bytes(_HEADER + 32 + 63)


def request_setup(reason, nvm=None):
    """Make the next start open the setup page."""
    nvm = _nvm() if nvm is None else nvm
    if bytes(nvm[_START:_START + 3]) == _MAGIC:
        nvm[_FLAG] = reason
    else:
        _write(nvm, reason, b"", b"")


def take_setup_request(nvm=None):
    """Why setup was requested (0 if it wasn't). Clears the request, so a restart tries WiFi again."""
    nvm = _nvm() if nvm is None else nvm
    if bytes(nvm[_START:_START + 3]) != _MAGIC or nvm[_FLAG] not in (SETUP_FAILED, SETUP_NO_WIFI, SETUP_CHANGE, SETUP_PLACE):
        return SETUP_NO
    reason = nvm[_FLAG]
    nvm[_FLAG] = SETUP_NO
    return reason


def forget_everything(nvm=None):
    """Forget the saved network and place, before giving the board away."""
    import place
    clear(nvm)
    place.clear(nvm)

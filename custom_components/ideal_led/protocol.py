"""Packet builders and parsers for TYPE2 (TURN / SGLS) controllers.

Pure Python: no Home Assistant or Bluetooth imports, so it can be unit tested.
Command builders return a 16 byte plaintext block (encrypted by the caller and
written to the command characteristic).  Bulk builders return raw packets for
the bulk characteristic.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

RGB = tuple[int, int, int]

BLOCK_SIZE = 16
BULK_CHUNK = 98  # payload bytes per bulk packet; packets are padded to this + 2
DRAWING_COUNT_UNIT = 99  # the app's DOOT frame count unit (not the chunk size)
SCENE_CHUNK = 91  # scene payload bytes per SPLAY frame
MAX_SCENES = 8
MIN_MULTICOLOURS = 2
MAX_MULTICOLOURS = 7
BASIC_PRESETS = 10
MICROPHONE_MODES = 5

# Multicolour preset 1..10 -> model byte on the wire
MULTICOLOUR_MODELS = (7, 8, 9, 0, 1, 2, 3, 4, 5, 6)

SCENE_BASIC = 0
SCENE_MULTICOLOUR = 1
SCENE_DRAWING = 4

# Fixed values, as used by the app and confirmed on hardware
SATURATION = 100
DRAW_RGB_MODE = 2
DRAW_RGB_SPEED = 100
DRAW_LIGHT = 50
RUN_MODE = 2
RUN_SPEED = 100


def _block(length: int, word: bytes, *args: int) -> bytes:
    data = bytes((length,)) + word + bytes(args)
    if len(data) > BLOCK_SIZE:
        raise ValueError(f"command {word!r} is longer than one block")
    return data.ljust(BLOCK_SIZE, b"\0")


def _check(name: str, value: int, low: int, high: int) -> int:
    if not low <= value <= high:
        raise ValueError(f"{name} must be {low}..{high}, got {value}")
    return value


def _flatten(colours: Iterable[RGB]) -> bytes:
    return b"".join(bytes(colour) for colour in colours)


# --- Direct commands ---------------------------------------------------------

def power(on: bool) -> bytes:
    return _block(5, b"TURN", int(on))


def basic(model: int, colour_1: RGB, colour_2: RGB, speed: int, reverse: bool) -> bytes:
    """Basic preset 0..9.  Model 0 with two equal colours is a solid colour."""
    _check("model", model, 0, BASIC_PRESETS - 1)
    _check("speed", speed, 1, 100)
    return _block(
        15, b"SGLS", model, int(not reverse), 100, speed, *colour_1, *colour_2, SATURATION
    )


def light(percent: int) -> bytes:
    return _block(6, b"LIGHT", _check("brightness", percent, 0, 100))


def speed(value: int) -> bytes:
    return _block(6, b"SPEED", _check("speed", value, 1, 100))


def direction(reverse: bool) -> bytes:
    return _block(7, b"DIRECT", int(reverse))


def locate() -> bytes:
    return _block(4, b"MOVE")


def version(kind: int) -> bytes:
    """kind 0 = PCB version, 1 = firmware version."""
    return _block(3, b"VE", _check("kind", kind, 0, 1))


def microphone(mode: int, sensitivity: int) -> bytes:
    _check("mode", mode, 0, MICROPHONE_MODES - 1)
    _check("sensitivity", sensitivity, 10, 100)
    return _block(6, b"MIC", 1, sensitivity, mode)


# --- Multicolour presets -----------------------------------------------------

def _check_multicolours(colours: Sequence[RGB]) -> None:
    _check("colour count", len(colours), MIN_MULTICOLOURS, MAX_MULTICOLOURS)


def multicolour_setup(preset: int, colour_count: int, speed: int, reverse: bool) -> bytes:
    """preset is zero-based (0..9)."""
    _check("preset", preset, 0, len(MULTICOLOUR_MODELS) - 1)
    _check("colour count", colour_count, MIN_MULTICOLOURS, MAX_MULTICOLOURS)
    _check("speed", speed, 1, 100)
    return _block(
        10, b"MULT", MULTICOLOUR_MODELS[preset], int(not reverse), 100, speed,
        colour_count, SATURATION,
    )


def multicolour_packets(colours: Sequence[RGB]) -> tuple[bytes, ...]:
    _check_multicolours(colours)
    return bulk_packets(_flatten(colours))


def bulk_packets(data: bytes) -> tuple[bytes, ...]:
    """Split into `length, index, data...` packets, each padded to full size.

    The length byte counts the index byte plus the data bytes in that packet.
    """
    chunks = [data[i : i + BULK_CHUNK] for i in range(0, len(data), BULK_CHUNK)]
    if not chunks or len(chunks) > 256:
        raise ValueError("bulk data must fill 1..256 packets")
    return tuple(
        bytes((len(chunk) + 1, index)) + chunk.ljust(BULK_CHUNK, b"\0")
        for index, chunk in enumerate(chunks)
    )


# --- Live drawing ------------------------------------------------------------

def drawing_enter() -> bytes:
    return _block(4, b"DEN", 0)


def draw_fill(count: int, colour: RGB) -> bytes:
    """Paint the first `count` LEDs one colour."""
    return _block(
        13, b"DOOD", 0, *divmod(_check("count", count, 1, 0xFFFF), 256),
        DRAW_RGB_MODE, DRAW_RGB_SPEED, *colour, DRAW_LIGHT,
    )


def draw_pixel(position: int, colour: RGB) -> bytes:
    """Paint one LED.  Positions are zero-based."""
    return _block(
        13, b"DOOD", 1, *divmod(_check("position", position, 0, 0xFFFF), 256),
        DRAW_RGB_MODE, DRAW_RGB_SPEED, *colour, DRAW_LIGHT,
    )


def expand_items(items: Iterable[Mapping], led_count: int) -> list[tuple[int, RGB]]:
    """Turn `{position | start+end, rgb}` items into (position, colour) pairs."""
    pixels: list[tuple[int, RGB]] = []
    for item in items:
        colour = tuple(item["rgb"])
        if "position" in item and "start" not in item and "end" not in item:
            start = end = item["position"]
        elif "start" in item and "end" in item and "position" not in item:
            start, end = item["start"], item["end"]
        else:
            raise ValueError("each item needs either position, or start and end")
        if not 0 <= start <= end < led_count:
            raise ValueError(
                f"positions must be 0..{led_count - 1} with start <= end, got {start}..{end}"
            )
        pixels.extend((position, colour) for position in range(start, end + 1))
    return pixels


def canvas(items: Iterable[Mapping], led_count: int) -> list[RGB]:
    """A full string of colours; LEDs not named by an item are black."""
    colours: list[RGB] = [(0, 0, 0)] * led_count
    for position, colour in expand_items(items, led_count):
        colours[position] = colour
    return colours


# --- Saved drawing -----------------------------------------------------------

def rle(colours: Sequence[RGB]) -> bytes:
    """Run-length records `count_hi count_lo R G B mode speed`, from LED 0."""
    data = bytearray()
    start = 0
    while start < len(colours):
        end = start + 1
        while end < len(colours) and colours[end] == colours[start]:
            end += 1
        data += (end - start).to_bytes(2, "big")
        data += bytes(colours[start])
        data += bytes((RUN_MODE, RUN_SPEED))
        start = end
    if not data:
        raise ValueError("a drawing needs at least one LED")
    return bytes(data)


def drawing_setup(data: bytes) -> bytes:
    # The app counts in 99 byte units although packets carry 98; mirror it.
    count = (len(data) + DRAWING_COUNT_UNIT - 1) // DRAWING_COUNT_UNIT
    return _block(4, b"DOOT", _check("drawing frame count", count, 1, 255))


def drawing_complete() -> bytes:
    return _block(6, b"DOOTCP")


def saved_drawing_play(on: bool) -> bytes:
    return _block(8, b"DTARTCY", int(on))


# --- Scene cycle -------------------------------------------------------------

def scene_basic(model: int, colour_1: RGB, colour_2: RGB, speed: int, reverse: bool) -> bytes:
    _check("model", model, 0, BASIC_PRESETS - 1)
    _check("speed", speed, 1, 100)
    return bytes((model, int(reverse), SATURATION, speed, 2, *colour_1, *colour_2))


def scene_multicolour(preset: int, colours: Sequence[RGB], speed: int, reverse: bool) -> bytes:
    _check("preset", preset, 0, len(MULTICOLOUR_MODELS) - 1)
    _check_multicolours(colours)
    _check("speed", speed, 1, 100)
    header = bytes(
        (MULTICOLOUR_MODELS[preset], int(reverse), SATURATION, speed, len(colours))
    )
    return header + _flatten(colours)


def scene_frames(interval: int, scenes: Sequence[tuple[int, bytes]]) -> tuple[bytes, ...]:
    """Frames for (scene_type, payload) scenes: a six byte header, then a chunk.

    Header: `length index scene_index interval_hi interval_lo scene_type`.
    The index counts frames across all scenes.
    """
    _check("interval", interval, 1, 0xFFFF)
    _check("scene count", len(scenes), 1, MAX_SCENES)
    frames: list[bytes] = []
    for scene_index, (scene_type, payload) in enumerate(scenes):
        if not payload:
            raise ValueError("a scene needs a payload")
        for offset in range(0, len(payload), SCENE_CHUNK):
            chunk = payload[offset : offset + SCENE_CHUNK]
            frames.append(
                bytes((len(chunk) + 5, len(frames), scene_index, *divmod(interval, 256), scene_type))
                + chunk
            )
    if len(frames) > 255:
        raise ValueError("scene cycle is too large")
    return tuple(frames)


def scene_setup(scene_count: int, frame_count: int) -> bytes:
    return _block(7, b"SPLAY", scene_count, frame_count)


def scene_complete() -> bytes:
    return _block(6, b"SPLACP")


def scene_cycle_play(on: bool) -> bytes:
    return _block(8, b"STARTCY", int(on))


# --- Notifications -----------------------------------------------------------

def notification_text(plain: bytes) -> str:
    """The ASCII reply word of a decrypted notification, e.g. 'MULTOK'."""
    if not plain:
        return ""
    return plain[1 : 1 + plain[0]].decode("ascii", errors="replace")


def parse_version(text: str) -> tuple[int, str] | None:
    """('V022.7.3.2') -> (0, '22.7.3.2').  None if not a version reply."""
    if len(text) > 2 and text[0] == "V" and text[1] in "01" and text[2].isdigit():
        return int(text[1]), text[2:]
    return None

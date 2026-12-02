"""Byte vectors are the ones confirmed against a real controller."""
import pytest

import protocol

RED, GREEN, BLUE, BLACK = (255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)


def block(text: str) -> bytes:
    return bytes.fromhex(text).ljust(16, b"\0")


def word(length: int, name: str, *args: int) -> bytes:
    return (bytes((length,)) + name.encode() + bytes(args)).ljust(16, b"\0")


def test_direct_commands():
    assert protocol.power(True) == block("05 54 55 52 4E 01")
    assert protocol.power(False) == block("05 54 55 52 4E 00")
    assert protocol.light(50) == word(6, "LIGHT", 0x32)
    assert protocol.light(10) == word(6, "LIGHT", 0x0A)
    assert protocol.speed(80) == word(6, "SPEED", 0x50)
    assert protocol.direction(True) == word(7, "DIRECT", 1)
    assert protocol.direction(False) == word(7, "DIRECT", 0)
    assert protocol.locate() == word(4, "MOVE")
    assert protocol.version(0) == word(3, "VE", 0)
    assert protocol.version(1) == word(3, "VE", 1)
    assert protocol.microphone(0, 100) == word(6, "MIC", 1, 0x64, 0)
    assert protocol.microphone(4, 100) == word(6, "MIC", 1, 0x64, 4)


def test_basic_presets():
    assert protocol.basic(0, RED, RED, 50, False) == word(
        15, "SGLS", 0x00, 0x01, 0x64, 0x32, 0xFF, 0, 0, 0xFF, 0, 0, 0x64
    )
    assert protocol.basic(1, RED, BLUE, 20, False) == word(
        15, "SGLS", 0x01, 0x01, 0x64, 0x14, 0xFF, 0, 0, 0, 0, 0xFF, 0x64
    )
    assert protocol.basic(9, RED, BLUE, 48, True)[5:7] == bytes((9, 0))
    with pytest.raises(ValueError):
        protocol.basic(10, RED, BLUE, 50, False)


def test_multicolour():
    assert protocol.multicolour_setup(0, 3, 50, False) == word(
        10, "MULT", 0x07, 0x01, 0x64, 0x32, 0x03, 0x64
    )
    assert protocol.multicolour_setup(0, 7, 50, False) == word(
        10, "MULT", 0x07, 0x01, 0x64, 0x32, 0x07, 0x64
    )
    models = [protocol.multicolour_setup(i, 3, 50, False)[5] for i in range(10)]
    assert models == [7, 8, 9, 0, 1, 2, 3, 4, 5, 6]

    (packet,) = protocol.multicolour_packets([RED, GREEN, BLUE])
    assert packet == bytes.fromhex("0A 00 FF 00 00 00 FF 00 00 00 FF").ljust(100, b"\0")

    (packet,) = protocol.multicolour_packets([RED] * 7)
    assert len(packet) == 100
    assert packet[:2] == bytes((22, 0))

    for colours in ([RED], [RED] * 8):
        with pytest.raises(ValueError):
            protocol.multicolour_packets(colours)


def test_live_drawing():
    assert protocol.drawing_enter() == word(4, "DEN", 0)
    assert protocol.draw_fill(100, BLACK) == word(
        13, "DOOD", 0x00, 0x00, 0x64, 0x02, 0x64, 0, 0, 0, 0x32
    )
    assert protocol.draw_pixel(0, GREEN) == word(
        13, "DOOD", 0x01, 0x00, 0x00, 0x02, 0x64, 0, 0xFF, 0, 0x32
    )
    assert protocol.draw_pixel(99, GREEN)[6:8] == bytes((0, 99))


def test_expand_items():
    items = [{"position": 3, "rgb": [0, 255, 0]}, {"start": 5, "end": 7, "rgb": RED}]
    assert protocol.expand_items(items, 100) == [
        (3, GREEN), (5, RED), (6, RED), (7, RED),
    ]
    for bad in (
        {"position": 100, "rgb": RED},
        {"start": 5, "end": 4, "rgb": RED},
        {"start": 5, "rgb": RED},
        {"position": 1, "start": 1, "end": 2, "rgb": RED},
        {"rgb": RED},
    ):
        with pytest.raises(ValueError):
            protocol.expand_items([bad], 100)


def test_canvas_later_items_win():
    colours = protocol.canvas(
        [{"start": 0, "end": 2, "rgb": RED}, {"position": 1, "rgb": GREEN}], 4
    )
    assert colours == [RED, GREEN, RED, BLACK]


def test_saved_drawing_one_packet():
    # Black LED 0, green LED 1, black to LED 99
    data = protocol.rle(protocol.canvas([{"position": 1, "rgb": GREEN}], 100))
    assert data == bytes.fromhex(
        "0001 000000 02 64" "0001 00FF00 02 64" "0062 000000 02 64"
    )
    assert protocol.drawing_setup(data) == word(4, "DOOT", 1)
    (packet,) = protocol.bulk_packets(data)
    assert packet == (bytes((22, 0)) + data).ljust(100, b"\0")
    assert protocol.drawing_complete() == word(6, "DOOTCP")
    assert protocol.saved_drawing_play(True) == word(8, "DTARTCY", 1)
    assert protocol.saved_drawing_play(False) == word(8, "DTARTCY", 0)


@pytest.mark.parametrize(
    "positions, length, last_header",
    [
        (range(0, 15, 2), 112, "0F 01"),  # displayed on hardware
        (range(1, 14, 2), 105, "08 01"),  # acknowledged on hardware
    ],
)
def test_saved_drawing_two_packets(positions, length, last_header):
    items = [{"position": p, "rgb": GREEN} for p in positions]
    data = protocol.rle(protocol.canvas(items, 100))
    assert len(data) == length
    assert protocol.drawing_setup(data) == word(4, "DOOT", 2)
    first, last = protocol.bulk_packets(data)
    assert len(first) == len(last) == 100
    assert first[:2] == bytes.fromhex("63 00")
    assert last[:2] == bytes.fromhex(last_header)
    assert first[2:] + last[2 : 2 + length - 98] == data


def test_scene_cycle_mixed_frames():
    multicolour = protocol.scene_multicolour(0, [RED, GREEN, BLUE], 50, False)
    drawing = protocol.rle(protocol.canvas([{"position": 0, "rgb": GREEN}], 100))
    frames = protocol.scene_frames(
        10, [(protocol.SCENE_MULTICOLOUR, multicolour), (protocol.SCENE_DRAWING, drawing)]
    )
    assert frames == (
        bytes.fromhex("13 00 00 00 0a 01 07 00 64 32 03 ff 00 00 00 ff 00 00 00 ff"),
        bytes.fromhex("13 01 01 00 0a 04 00 01 00 ff 00 02 64 00 63 00 00 00 02 64"),
    )
    assert protocol.scene_setup(2, len(frames)) == word(7, "SPLAY", 2, 2)
    assert protocol.scene_complete() == word(6, "SPLACP")
    assert protocol.scene_cycle_play(True) == word(8, "STARTCY", 1)
    assert protocol.scene_cycle_play(False) == word(8, "STARTCY", 0)


def test_scene_cycle_basic_frame():
    (frame,) = protocol.scene_frames(
        300, [(protocol.SCENE_BASIC, protocol.scene_basic(0, RED, RED, 50, False))]
    )
    assert frame == bytes.fromhex("10 00 00 01 2c 00" "00 00 64 32 02 ff0000 ff0000")
    assert len(frame) == 17


def test_scene_cycle_splits_large_scenes():
    # 100 single-LED runs = 700 bytes = 8 frames of up to 91 payload bytes
    alternating = [{"position": p, "rgb": GREEN} for p in range(0, 100, 2)]
    drawing = protocol.rle(protocol.canvas(alternating, 100))
    solid = protocol.scene_basic(0, RED, RED, 50, False)
    frames = protocol.scene_frames(
        10, [(protocol.SCENE_DRAWING, drawing), (protocol.SCENE_BASIC, solid)]
    )
    assert len(frames) == 9
    assert [f[1] for f in frames] == list(range(9))
    assert [f[2] for f in frames] == [0] * 8 + [1]
    assert frames[0][0] == 91 + 5
    assert b"".join(f[6:] for f in frames[:8]) == drawing


def test_scene_cycle_limits():
    solid = (protocol.SCENE_BASIC, protocol.scene_basic(0, RED, RED, 50, False))
    with pytest.raises(ValueError):
        protocol.scene_frames(10, [solid] * 9)
    with pytest.raises(ValueError):
        protocol.scene_frames(10, [])
    with pytest.raises(ValueError):
        protocol.scene_frames(0, [solid])


def test_notifications():
    def reply(length, text, tail=b"\x01"):
        return (bytes((length,)) + text.encode()).ljust(15, b"\0") + tail

    assert protocol.notification_text(reply(6, "TURNOK")) == "TURNOK"
    assert protocol.notification_text(reply(6, "MULTOK")) == "MULTOK"
    assert protocol.notification_text(reply(8, "MULTCPOK")) == "MULTCPOK"
    assert protocol.notification_text(reply(8, "DOOTREOK")) == "DOOTREOK"
    sgls = bytes.fromhex("06 53 47 4C 53 4F 4B 64 32 FF 00 00 FF 00 00 65")
    assert protocol.notification_text(sgls) == "SGLSOK"
    assert protocol.notification_text(b"") == ""

    pcb = protocol.notification_text(reply(10, "V022.7.3.2"))
    firmware = protocol.notification_text(reply(12, "V122.3.137.3"))
    assert protocol.parse_version(pcb) == (0, "22.7.3.2")
    assert protocol.parse_version(firmware) == (1, "22.3.137.3")
    assert protocol.parse_version("TURNOK") is None

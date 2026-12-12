"""RoWrite transfer frames, point decoding and stroke segmentation."""

from dataclasses import dataclass
from enum import IntEnum
import hashlib
import struct

SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
WRITE = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
SMALL = "6e400005-b5a3-f393-e0a9-e50e24dcca9e"
BIG = "6e400006-b5a3-f393-e0a9-e50e24dcca9e"
MAX_FRAME = 32 * 1024 * 1024  # Local allocation limit, not a device limit.


class ProtocolError(ValueError):
    pass


class Query(IntEnum):
    WORK_MODE = 0x01
    BATTERY = 0x02
    STORAGE = 0x03
    VERSION = 0x04
    SECURITY_STATE = 0x10
    TRANSFER_PROTOCOL = 0x21
    PAGE = 0x31
    PAGE_SIZE = 0x32


class Verification(IntEnum):
    OWNER = 0x14
    PASSWORD = 0x16


def encode_verification(command: Verification, password: str | None = None) -> bytes:
    if not isinstance(command, Verification):
        raise ProtocolError("Only named password verification commands may be sent")
    if command == Verification.OWNER:
        if password is not None:
            raise ProtocolError("Verification preflight has no payload")
        payload = b""
    else:
        if not isinstance(password, str) or not password:
            raise ProtocolError("A nonempty device password is required")
        middle = hashlib.md5(password.encode("utf-8")).hexdigest()[8:24]
        payload = hashlib.md5((middle + middle).encode("ascii")).hexdigest()[8:23].encode("ascii")
    return struct.pack(">BI", command, 5 + len(payload)) + payload


def encode_query(command: Query, page_index: int | None = None) -> bytes:
    """Strict allowlist; even arbitrary numeric command IDs are rejected."""
    if not isinstance(command, Query):
        raise ProtocolError("Only named, reviewed queries may be sent")
    payload = b""
    if command in (Query.PAGE, Query.PAGE_SIZE):
        if type(page_index) is not int or not 0 <= page_index <= 0xFFFFFFFF:
            raise ProtocolError("Page index must be an unsigned 32-bit integer")
        payload = struct.pack(">I", page_index)
    elif page_index is not None:
        raise ProtocolError("This query has no payload")
    return struct.pack(">BI", command, 5 + len(payload)) + payload


@dataclass(frozen=True)
class Frame:
    command: int
    payload: bytes


class FrameAssembler:
    """One instance per characteristic; continuation notifications have no header.

    A timeout, malformed frame or disconnect requires a new connection.
    """

    def __init__(self, maximum: int = MAX_FRAME):
        self.maximum = maximum
        self.buffer = bytearray()
        self.expected: int | None = None

    def feed(self, chunk: bytes) -> Frame | None:
        if not chunk:
            raise ProtocolError("Empty notification")
        if self.expected is None:
            if len(chunk) < 5:
                raise ProtocolError("First notification lacks the five-byte header")
            self.expected = struct.unpack_from(">I", chunk, 1)[0]
            if not 5 <= self.expected <= self.maximum:
                raise ProtocolError("Invalid or oversized frame length")
        if len(self.buffer) + len(chunk) > self.expected:
            raise ProtocolError("Notification exceeds declared frame length")
        self.buffer.extend(chunk)
        if len(self.buffer) != self.expected:
            return None
        result = Frame(self.buffer[0], bytes(self.buffer[5:]))
        self.buffer.clear()
        self.expected = None
        return result


def successful(frame: Frame, command: Query | Verification, minimum: int) -> bytes:
    if frame.command != command:
        raise ProtocolError("Unexpected response command")
    if not frame.payload:
        raise ProtocolError("Response lacks status")
    if frame.payload[0] != 0:
        raise ProtocolError(f"Device returned status {frame.payload[0]} for {command.name}")
    if len(frame.payload) < minimum:
        raise ProtocolError("Truncated response")
    return frame.payload


@dataclass(frozen=True)
class StorageInfo:
    total_bytes: int
    used_bytes: int
    page_count: int
    page_types: bytes


def parse_storage(frame: Frame) -> StorageInfo:
    data = successful(frame, Query.STORAGE, 13)
    total, used, count = struct.unpack_from(">III", data, 1)
    if len(data) not in (13, 13 + count):
        raise ProtocolError("Unexpected page-type metadata length")
    return StorageInfo(total, used, count, data[13:])


def parse_page(frame: Frame, expected_index: int) -> bytes:
    data = successful(frame, Query.PAGE, 9)
    index, length = struct.unpack_from(">II", data, 1)
    if index != expected_index or len(data) != 9 + length:
        raise ProtocolError("Page index or byte count mismatch")
    return data[9:]


@dataclass(frozen=True)
class Point:
    x: int
    y: int
    pressure: int
    time: int


def decode_points(data: bytes, *, encoding: str) -> list[Point]:
    """Decode full10, compressed, or stored records. Never auto-detect by length.

    Compressed data must start with a complete ten-byte record.
    Never discard a leading partial stroke to obtain a plausible image.
    """
    if encoding == "full10":
        if len(data) % 10:
            raise ProtocolError("Incomplete ten-byte point")
        return [Point(*values) for values in struct.iter_unpack(">HHHI", data)]
    if encoding == "stored":
        # Leading pen-up samples have no timestamp. Never skip ink.
        offset = 0
        while offset < len(data):
            if len(data) - offset < 6:
                raise ProtocolError("Incomplete stored point")
            if struct.unpack_from(">H", data, offset + 4)[0]:
                break
            offset += 6
        if data and offset == len(data):
            raise ProtocolError("Stored page lacks a timestamped stroke")
        data = data[offset:]
    elif encoding != "compressed":
        raise ProtocolError("Choose full10, compressed or stored explicitly")
    if not data:
        return []
    if len(data) < 10:
        raise ProtocolError("Compressed page lacks initial timestamp")
    points = [Point(*struct.unpack_from(">HHHI", data))]
    offset = 10
    while offset < len(data):
        if len(data) - offset < 6:
            raise ProtocolError("Incomplete compressed point")
        x, y, pressure = struct.unpack_from(">HHH", data, offset)
        offset += 6
        previous = points[-1]
        if pressure > 0 and previous.pressure == 0:
            if len(data) - offset < 4:
                raise ProtocolError("Stroke start lacks timestamp")
            time = struct.unpack_from(">I", data, offset)[0]
            offset += 4
        else:
            time = (previous.time + 8) & 0xFFFFFFFF
        points.append(Point(x, y, pressure, time))
    return points


def strokes(points: list[Point]) -> list[list[Point]]:
    """Pressure zero ends a stroke; gaps over 300 ticks start a new stroke."""
    result: list[list[Point]] = []
    current: list[Point] = []
    for point in points:
        if current and ((point.time - current[-1].time) & 0xFFFFFFFF) > 300:
            result.append(current)
            current = []
        if point.pressure == 0:
            if current:
                result.append(current)
                current = []
        else:
            current.append(point)
    if current:
        result.append(current)
    return result

"""Kite binary WebSocket packets (pure). Layouts and sizes: docs/spec/08-kite-verified.md.

Frame = int16 packet count, then per packet an int16 length and the packet; 1 byte = heartbeat.
Packet sizes: 8 ltp, 44 quote, 184 full (tradable); 28 quote / 32 full (index). Fields are
big-endian int32 (endianness is not documented: assumed, see spec/08); prices are paise (/100).
"""

import struct
from dataclasses import dataclass, field
from datetime import UTC, datetime

from nifty.marketdata.base import ErrorCode, ProviderError

PRICE_DIV = 100.0
CURRENCY_DIV = 10_000_000.0  # currency segments only; not used for NSE/NFO


Level = tuple[float, float, int] | None  # price, qty, orders; None = empty level


@dataclass(frozen=True)
class Depth:
    """Full-mode market depth: 5 bid and 5 ask levels, best first."""

    bids: tuple[Level, ...]
    asks: tuple[Level, ...]


@dataclass(frozen=True)
class PacketTick:
    token: int
    ltp: float
    exchange_ts: datetime | None = None  # absent in ltp/quote packets
    last_ts: datetime | None = None
    volume: float | None = None  # day's cumulative traded volume (None for the index)
    oi: float | None = None
    bid: float | None = None
    ask: float | None = None
    bid_qty: float | None = None
    ask_qty: float | None = None
    last_qty: float | None = None  # quantity of the last trade (quote/full)
    total_buy_qty: float | None = None  # pending buy quantity across the book (quote/full)
    total_sell_qty: float | None = None
    is_index: bool = False
    size: int = 0
    depth: Depth | None = None  # full packets of tradables only


@dataclass
class FrameResult:
    ticks: list[PacketTick] = field(default_factory=list)
    heartbeat: bool = False
    errors: list[str] = field(default_factory=list)  # malformed packets: skipped, never fatal


def _ts(sec: int) -> datetime | None:
    return datetime.fromtimestamp(sec, UTC) if sec > 0 else None


def split_frame(data: bytes) -> list[bytes]:
    """Packets of one binary message. A 1-byte message is a heartbeat (no packets)."""
    if len(data) <= 1:
        return []
    if len(data) < 2:
        raise ProviderError(ErrorCode.BAD_DATA, "frame too short")
    (n,) = struct.unpack_from(">H", data, 0)
    pos, out = 2, []
    for i in range(n):
        if pos + 2 > len(data):
            raise ProviderError(ErrorCode.BAD_DATA, f"frame truncated before packet {i}")
        (ln,) = struct.unpack_from(">H", data, pos)
        pos += 2
        if ln == 0 or pos + ln > len(data):
            raise ProviderError(ErrorCode.BAD_DATA, f"packet {i} length {ln} overruns the frame")
        out.append(data[pos : pos + ln])
        pos += ln
    return out


def parse_packet(p: bytes, div: float = PRICE_DIV) -> PacketTick:
    n = len(p)
    if n not in (8, 28, 32, 44, 184):
        raise ProviderError(ErrorCode.BAD_DATA, f"unknown packet size {n}")

    def i32(off: int) -> int:
        return int(struct.unpack_from(">i", p, off)[0])

    token, ltp = i32(0), i32(4) / div
    if n == 8:
        return PacketTick(token, ltp, size=n)
    if n in (28, 32):  # index: token ltp high low open close change [exchange_ts]
        return PacketTick(
            token, ltp, exchange_ts=_ts(i32(28)) if n == 32 else None, is_index=True, size=n
        )
    volume = float(i32(16))
    lq, tbq, tsq = float(i32(8)), float(i32(20)), float(i32(24))
    if n == 44:
        return PacketTick(
            token, ltp, volume=volume, size=n, last_qty=lq, total_buy_qty=tbq, total_sell_qty=tsq
        )
    d = _levels(p, div)
    b, a = d.bids[0], d.asks[0]
    return PacketTick(
        token, ltp, exchange_ts=_ts(i32(60)), last_ts=_ts(i32(44)), volume=volume,
        oi=float(i32(48)), bid=b[0] if b else None, ask=a[0] if a else None,
        bid_qty=b[1] if b else None, ask_qty=a[1] if a else None, size=n,
        last_qty=lq, total_buy_qty=tbq, total_sell_qty=tsq, depth=d,
    )  # fmt: skip


def _levels(p: bytes, div: float) -> Depth:
    """10 depth entries from offset 64 (12 B each: qty int32, price int32, orders int16, pad)."""
    out: list[Level] = []
    for k in range(10):
        q, px, n = struct.unpack_from(">iih", p, 64 + 12 * k)
        out.append((px / div, float(q), int(n)) if px else None)
    return Depth(bids=tuple(out[:5]), asks=tuple(out[5:]))


def parse_frame(data: bytes, div: float = PRICE_DIV) -> FrameResult:
    """Never raises: malformed frames/packets are reported in `errors` and skipped."""
    res = FrameResult(heartbeat=len(data) == 1)
    try:
        packets = split_frame(data)
    except ProviderError as e:
        res.errors.append(str(e))
        return res
    for pk in packets:
        try:
            res.ticks.append(parse_packet(pk, div))
        except ProviderError as e:
            res.errors.append(str(e))
    return res

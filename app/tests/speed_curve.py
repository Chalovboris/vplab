# -*- coding: utf-8 -*-
"""Кривая скорость/джойстик для pan и tilt + задержка остановки."""
import asyncio
import json
import struct
import time
from pathlib import Path

from bleak import BleakClient, BleakScanner

WRITE = "0000ff01-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ff02-0000-1000-8000-00805f9b34fb"
OUT = Path(__file__).resolve().parents[1] / "docs" / "probe"


def crc16(d):
    c = 0
    for b in d:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def frame(dest, ctype, cid, data=b""):
    body = bytes([3, dest]) + struct.pack("<H", (ctype << 13) | cid) + bytes([0]) + \
           struct.pack("<H", len(data)) + data
    return b"\xa5\x5a" + body + struct.pack("<H", crc16(body))


def joy(c, p):
    return frame(0, 0, 0x0E, bytes([0]) + struct.pack("<h", int(c)) + struct.pack("<h", int(p)))


def s16(lo, hi):
    v = lo | (hi << 8)
    return v - 0x10000 if v & 0x8000 else v


class S:
    def __init__(self):
        self.buf = bytearray()
        self.pan = self.tilt = 0.0
        self.t = 0.0

    def feed(self, chunk):
        self.buf.extend(chunk)
        while True:
            i = self.buf.find(b"\xa5\x5a")
            if i < 0:
                self.buf.clear()
                return
            if i:
                del self.buf[:i]
            if len(self.buf) < 9:
                return
            ln = self.buf[7] | (self.buf[8] << 8)
            end = 9 + ln
            if len(self.buf) < end + 2:
                return
            body = bytes(self.buf[2:end])
            if crc16(body) == (self.buf[end] | (self.buf[end + 1] << 8)):
                cid = self.buf[4] | ((self.buf[5] & 0x1F) << 8)
                d = bytes(self.buf[9:end])
                if cid == 0x1E and len(d) >= 16:
                    self.tilt = s16(d[1], d[2]) / 100.0
                    self.pan = s16(d[5], d[6]) / 100.0
                    self.t = time.monotonic()
                del self.buf[:end + 2]
            else:
                del self.buf[:1]


async def burst(client, s, axis, value, seconds=1.0):
    period = 1.0 / 30
    start = s.pan if axis == "pan" else s.tilt
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        await client.write_gatt_char(WRITE, joy(-value, 0) if axis == "pan" else joy(0, value),
                                     response=False)
        await asyncio.sleep(period)
    end_pos = s.pan if axis == "pan" else s.tilt
    elapsed = time.monotonic() - t0
    # нули
    for _ in range(30):
        await client.write_gatt_char(WRITE, joy(0, 0), response=False)
        await asyncio.sleep(period)
    await asyncio.sleep(0.25)
    stopped = s.pan if axis == "pan" else s.tilt
    coast = stopped - end_pos
    return {
        "axis": axis, "value": value,
        "delta": round(end_pos - start, 2),
        "seconds": round(elapsed, 2),
        "deg_per_s": round(abs(end_pos - start) / max(elapsed, 0.1), 2),
        "coast_deg": round(coast, 2),
    }


async def main():
    device = await BleakScanner.find_device_by_filter(
        lambda d, a: "FY_SCORP" in (d.name or a.local_name or ""), timeout=25)
    if device is None:
        print("не найдено")
        return 2
    s = S()
    rows = []
    async with BleakClient(device, timeout=25) as client:
        await client.start_notify(NOTIFY, lambda _x, d: s.feed(bytes(d)))
        await asyncio.sleep(1.5)
        print(f"старт pan={s.pan:.2f} tilt={s.tilt:.2f}")
        for axis in ("pan", "tilt"):
            direction = -1 if axis == "pan" else 1
            for value in (150, 300, 500, 800, 1024):
                row = await burst(client, s, axis, value * direction)
                rows.append(row)
                print(row, flush=True)
                # вернуть примерно назад той же скоростью
                await burst(client, s, axis, -value * direction)
        print(f"конец pan={s.pan:.2f} tilt={s.tilt:.2f}")
        await client.stop_notify(NOTIFY)
    (OUT / "speed_curve.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", OUT / "speed_curve.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

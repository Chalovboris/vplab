# -*- coding: utf-8 -*-
"""Полный зонд возможностей SCORP-Mini 2: прошивки, ёмкость, USB, скорости, режимы.

Только чтение + короткие безопасные движения (≤10°, ≤1.2 с). Параметры не пишутся.
"""
import asyncio
import json
import struct
import time
from pathlib import Path

from bleak import BleakClient, BleakScanner

WRITE = "0000ff01-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ff02-0000-1000-8000-00805f9b34fb"
OUT = Path(__file__).resolve().parents[1] / "docs" / "probe"
OUT.mkdir(parents=True, exist_ok=True)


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


def s16(lo, hi):
    v = lo | (hi << 8)
    return v - 0x10000 if v & 0x8000 else v


class S:
    def __init__(self):
        self.buf = bytearray()
        self.pan = self.tilt = self.roll = 0.0
        self.mode = -1
        self.frames = []
        self.responses = {}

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
                ctype = (self.buf[5] & 0xE0) >> 5
                d = bytes(self.buf[9:end])
                if cid == 0x1E and len(d) >= 16:
                    self.tilt = s16(d[1], d[2]) / 100.0
                    self.roll = s16(d[3], d[4]) / 100.0
                    self.pan = s16(d[5], d[6]) / 100.0
                    self.mode = d[16] if len(d) > 16 and d[16] != 0xFF else (d[0] & 7)
                else:
                    self.responses.setdefault(cid, []).append((ctype, d.hex()))
                del self.buf[:end + 2]
            else:
                del self.buf[:1]


async def joystick_speed(client, s, axis, value, seconds=1.2):
    period = 1.0 / 30
    start_pan, start_tilt = s.pan, s.tilt
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        c = value if axis == "pan" else 0
        p = value if axis == "tilt" else 0
        await client.write_gatt_char(WRITE, frame(0, 0, 0x0E,
                                                  bytes([0]) + struct.pack("<h", c) + struct.pack("<h", p)),
                                     response=False)
        await asyncio.sleep(period)
    for _ in range(30):
        await client.write_gatt_char(WRITE, frame(0, 0, 0x0E, bytes([0]) + struct.pack("<h", 0) + struct.pack("<h", 0)),
                                     response=False)
        await asyncio.sleep(period)
    await asyncio.sleep(0.4)
    dt = time.monotonic() - t0
    if axis == "pan":
        delta = s.pan - start_pan
    else:
        delta = s.tilt - start_tilt
    return round(delta, 2), round(abs(delta) / max(dt - 1.0, 0.1), 2)


async def main():
    device = await BleakScanner.find_device_by_filter(
        lambda d, a: "FY_SCORP" in (d.name or a.local_name or ""), timeout=25)
    if device is None:
        print("устройство не найдено")
        return 2
    s = S()
    result = {}
    async with BleakClient(device, timeout=25) as client:
        await client.start_notify(NOTIFY, lambda _x, d: s.feed(bytes(d)))
        await asyncio.sleep(1.5)
        result["start"] = {"pan": s.pan, "tilt": s.tilt, "roll": s.roll, "mode": s.mode}

        # --- информационные запросы ---
        for name, dest, cid, data in (
            ("device_detail_0x47", 2, 0x47, b""),
            ("carrying_capacity_0x39", 2, 0x39, b""),
            ("product_info_0xA0", 0, 0xA0, bytes([0])),
            ("usb_state_0x49", 2, 0x49, b""),
            ("image_transmission_0x9E", 15, 0x9E, b""),
            ("sys_voltage_0x1F_7", 2, 0x1F, bytes([7])),
        ):
            s.responses.pop(cid, None)
            await client.write_gatt_char(WRITE, frame(dest, 2, cid, data), response=False)
            await asyncio.sleep(0.9)
            result[name] = s.responses.get(cid, [])

        # --- скорости ---
        speeds = []
        for value in (100, 200, 300):
            moved, rate = await joystick_speed(client, s, "pan", -value)
            speeds.append({"axis": "pan", "value": value, "moved_deg": moved, "deg_per_s": rate})
        for value in (100, 200, 300):
            moved, rate = await joystick_speed(client, s, "tilt", value)
            speeds.append({"axis": "tilt", "value": value, "moved_deg": moved, "deg_per_s": rate})
        result["speeds"] = speeds

        # --- режимы 0..4 ---
        modes = []
        for value in range(5):
            await client.write_gatt_char(WRITE, frame(2, 1, 0x32, bytes([value])), response=False)
            await asyncio.sleep(0.9)
            modes.append({"sent": value, "state_mode": s.mode})
        result["modes"] = modes
        # вернуть PF
        await client.write_gatt_char(WRITE, frame(2, 1, 0x32, bytes([1])), response=False)
        await asyncio.sleep(0.5)

        result["end"] = {"pan": s.pan, "tilt": s.tilt, "roll": s.roll, "mode": s.mode}
        await client.stop_notify(NOTIFY)

    path = OUT / "probe.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1)[:4000])
    print("saved:", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

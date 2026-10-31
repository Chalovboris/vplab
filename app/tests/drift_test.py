# -*- coding: utf-8 -*-
"""Исследование дрейфа осей и причин защиты (только чтение, без записи параметров).

Фазы: LOCK 120 с → PF 120 с. Пишет CSV 10 Гц и все кадры защиты/предупреждений с кодами.
"""
import asyncio
import csv
import statistics
import struct
import time
from pathlib import Path

from bleak import BleakClient, BleakScanner

WRITE = "0000ff01-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ff02-0000-1000-8000-00805f9b34fb"
OUT = Path(__file__).resolve().parents[1] / "docs" / "drift"
OUT.mkdir(parents=True, exist_ok=True)

SHUTDOWN_REASONS = {
    0: "низкое питание", 1: "перегрев", 2: "нет нагрузки (пустой ход)",
    3: "перегрузка", 4: "тряска/вибрация", 5: "внутренняя ошибка",
    6: "внутренняя ошибка", 7: "внутренняя ошибка",
    8: "ось tilt не разблокирована", 9: "ось roll не разблокирована",
    10: "ось pan не разблокирована",
}
FOLLOW_MODES = {"LOCK": 0, "PF": 1}


def crc16(d: bytes) -> int:
    c = 0
    for b in d:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def frame(dest: int, ctype: int, cid: int, data: bytes = b"") -> bytes:
    body = bytes([3, dest]) + struct.pack("<H", (ctype << 13) | cid) + bytes([0]) + \
           struct.pack("<H", len(data)) + data
    return b"\xa5\x5a" + body + struct.pack("<H", crc16(body))


def s16(lo: int, hi: int) -> int:
    v = lo | (hi << 8)
    return v - 0x10000 if v & 0x8000 else v


class Logger:
    def __init__(self) -> None:
        self.buf = bytearray()
        self.rows = []
        self.events = []
        self.voltage = None
        self.strengths = (0, 0, 0)

    def feed(self, chunk: bytes) -> None:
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
                now = time.time()
                if cid == 0x1E and ln >= 16:
                    pan = s16(d[5], d[6]) / 100.0
                    tilt = s16(d[1], d[2]) / 100.0
                    roll = s16(d[3], d[4]) / 100.0
                    task = d[9]
                    self.strengths = (d[10], d[11], d[12])
                    self.rows.append((now, pan, tilt, roll, task, *self.strengths))
                elif cid == 0x62:
                    code = d[0] if d else -1
                    self.events.append((now, "ЗАЩИТА", code,
                                        SHUTDOWN_REASONS.get(code, "неизвестно")))
                elif cid == 0x77:
                    self.events.append((now, "предупреждение", d[0] if d else -1, ""))
                elif cid == 0x1F and len(d) >= 3 and d[0] == 7:
                    self.voltage = s16(d[1], d[2])
                del self.buf[:end + 2]
            else:
                del self.buf[:1]


def slope(rows, index: int) -> float:
    """Линейный тренд °/мин по МНК."""
    if len(rows) < 10:
        return 0.0
    t0 = rows[0][0]
    xs = [r[0] - t0 for r in rows]
    ys = [r[index] for r in rows]
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs) or 1e-9
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom * 60.0


def summarize(phase: str, rows) -> dict:
    if not rows:
        return {"phase": phase, "samples": 0}
    res = {"phase": phase, "samples": len(rows),
           "duration_s": round(rows[-1][0] - rows[0][0], 1),
           "voltage": None}
    for name, idx in (("pan", 1), ("tilt", 2), ("roll", 3)):
        vals = [r[idx] for r in rows]
        res[f"{name}_first"] = round(vals[0], 2)
        res[f"{name}_last"] = round(vals[-1], 2)
        res[f"{name}_drift_per_min"] = round(slope(rows, idx), 3)
        res[f"{name}_noise"] = round(statistics.pstdev(vals), 3)
    return res


async def read_voltage(client: BleakClient, logger: Logger) -> None:
    await client.write_gatt_char(WRITE, frame(2, 2, 0x1F, bytes([7])), response=False)
    await asyncio.sleep(0.6)


async def main() -> int:
    device = await BleakScanner.find_device_by_filter(
        lambda d, a: "FY_SCORP" in (d.name or a.local_name or ""), timeout=25)
    if device is None:
        print("устройство не найдено (спит/выключено)")
        return 2

    logger = Logger()
    async with BleakClient(device, timeout=25) as client:
        await client.start_notify(NOTIFY, lambda _s, data: logger.feed(bytes(data)))
        await asyncio.sleep(2.0)
        await read_voltage(client, logger)
        print(f"напряжение (sys param 7): {logger.voltage}")
        print(f"старт: pan={logger.rows[-1][1]:+.2f} tilt={logger.rows[-1][2]:+.2f} "
              f"roll={logger.rows[-1][3]:+.2f}") if logger.rows else None

        phases = []
        for mode_name, seconds in (("LOCK", 120), ("PF", 120)):
            await client.write_gatt_char(WRITE, frame(2, 1, 0x32, bytes([FOLLOW_MODES[mode_name]])),
                                         response=False)
            await asyncio.sleep(1.5)
            phase_rows = []
            start = time.monotonic()
            while time.monotonic() - start < seconds:
                before = len(logger.rows)
                await asyncio.sleep(0.5)
                phase_rows.extend(logger.rows[before:])
                if logger.events:
                    break
            phases.append((mode_name, phase_rows))
            print(f"фаза {mode_name}: {len(phase_rows)} кадров, защита: "
                  f"{[e for e in logger.events][-3:] if logger.events else 'нет'}", flush=True)
            if logger.events:
                break

        csv_path = OUT / "drift.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(["t", "pan", "tilt", "roll", "task", "s_pitch", "s_roll", "s_pan"])
            writer.writerows(logger.rows)
        print(f"CSV: {csv_path} ({len(logger.rows)} строк)")

        summary = []
        for name, rows in phases:
            item = summarize(name, rows)
            item["voltage"] = logger.voltage
            summary.append(item)
            print(item)
        print("события:", logger.events[:10])
        await client.stop_notify(NOTIFY)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

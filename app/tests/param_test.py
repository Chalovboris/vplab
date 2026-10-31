# -*- coding: utf-8 -*-
"""Живой тест пользовательского параметра 22 (поправка горизонтали): чтение и запись."""
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bleak import BleakClient, BleakScanner  # noqa: E402

from feiyu_app.core.protocol import (  # noqa: E402
    StreamParser,
    build_frame,
    user_param_frame,
)

WRITE = "0000ff01-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ff02-0000-1000-8000-00805f9b34fb"
PARAM = 22


async def main() -> int:
    device = await BleakScanner.find_device_by_filter(
        lambda d, a: "FY_SCORP" in (d.name or a.local_name or ""), timeout=20)
    if device is None:
        print("устройство не найдено (спит?)")
        return 2
    parser = StreamParser()
    async with BleakClient(device, timeout=25) as client:
        await client.start_notify(NOTIFY, lambda _s, data: parser.feed(bytes(data)))
        await asyncio.sleep(1.2)

        # чтение
        parser.state.last_param = None
        await client.write_gatt_char(WRITE, build_frame(2, 2, 0x20, bytes([PARAM])), response=False)
        value = None
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            last = parser.state.last_param
            if last and last[0] == PARAM:
                value = last[1]
                break
            await asyncio.sleep(0.05)
        print(f"прочитано param {PARAM}: {value}")

        # запись того же значения (безопасно) и повторное чтение
        target = value if value is not None else 0
        await client.write_gatt_char(WRITE, user_param_frame(PARAM, target), response=False)
        await asyncio.sleep(0.8)
        parser.state.last_param = None
        await client.write_gatt_char(WRITE, build_frame(2, 2, 0x20, bytes([PARAM])), response=False)
        back = None
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            last = parser.state.last_param
            if last and last[0] == PARAM:
                back = last[1]
                break
            await asyncio.sleep(0.05)
        print(f"после записи {target}: {back}")
        print("OK" if back == target else "НЕ СОВПАЛО")
        await client.stop_notify(NOTIFY)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

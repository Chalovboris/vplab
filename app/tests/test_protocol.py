# -*- coding: utf-8 -*-
"""Юнит-тест разбора телеметрии: непрерывный pan через границу ±180°."""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from feiyu_app.core.protocol import StreamParser, build_frame  # noqa: E402


def state_frame(pan: float, tilt: float = 0.0, roll: float = 0.0, mode: int = 1,
                task: int = 0) -> bytes:
    payload = bytearray(17)
    payload[0] = mode
    struct.pack_into("<h", payload, 1, int(tilt * 100))
    struct.pack_into("<h", payload, 3, int(roll * 100))
    struct.pack_into("<h", payload, 5, int(pan * 100) if -180 <= pan < 180 else 0)
    payload[9] = task
    payload[10:13] = bytes([10, 10, 10])
    payload[13] = 255
    payload[14:16] = (0x2024).to_bytes(2, "little")
    payload[16] = mode
    return build_frame(0, 0, 0x1E, bytes(payload))


def main() -> int:
    parser = StreamParser()
    sequence = [170.0, 179.0, -179.0, -170.0, -160.0]
    for pan in sequence:
        parser.feed(state_frame(pan))

    st = parser.state
    print(f"raw={sequence}")
    print(f"unwrapped={st.pan:+.2f}°, wraps={st.pan_wraps}, raw_last={st.pan_raw:+.2f}")
    ok = abs(st.pan - 200.0) < 0.01 and st.pan_wraps == 1
    print("OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

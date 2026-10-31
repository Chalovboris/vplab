# -*- coding: utf-8 -*-
"""Плавность камеры в UE: подаём гладкую синусоиду и меряем дрожание отклика.

Считает:
  • частоту применения команд в редакторе (по ответам драйвера);
  • дрожание: RMS остатка от идеальной синусоиды и std приращений;
  • FPS редактора (если доступен unreal.SystemLibrary.get_average_fps).
"""
from __future__ import annotations

import json
import math
import socket
import statistics
import time

PORT = 55557
DURATION = float(60)
AMPLITUDE = 20.0
FREQ = 0.25  # Гц


def call(code: str, timeout: float = 10.0) -> dict:
    with socket.create_connection(("127.0.0.1", PORT), timeout=timeout) as sock:
        sock.sendall((json.dumps({"id": 1, "code": code}) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode("utf-8", "replace").splitlines()[0])


def main() -> int:
    fps_reply = call("""
import unreal
fps = None
for name in ("get_average_fps", "get_fps"):
    fn = getattr(unreal.SystemLibrary, name, None)
    if fn:
        try:
            fps = float(fn())
            break
        except Exception:
            pass
result = {"fps": fps}
""")
    print("FPS редактора:", (fps_reply.get("result") or {}).get("fps"))

    call("import vp_camera_driver as d; result = d.set_fov(90)")
    start = time.time()
    samples = []
    applied = 0
    while time.time() - start < DURATION:
        t = time.time() - start
        pan = AMPLITUDE * math.sin(2 * math.pi * FREQ * t)
        tilt = 5.0 * math.sin(2 * math.pi * FREQ * t * 1.7)
        reply = call(f"import vp_camera_driver as d; result = d.set_angles({pan:.3f}, {tilt:.3f}, 0.0)")
        applied += 1
        state = (reply.get("result") or {})
        if "yaw" in state:
            samples.append((t, pan, float(state["yaw"])))
        time.sleep(1 / 60)

    duration = time.time() - start
    residuals = [abs((-pan) - yaw) for _t, pan, yaw in samples]
    deltas = [samples[i][2] - samples[i - 1][2] for i in range(1, len(samples))]
    report = {
        "duration_s": round(duration, 1),
        "commands": applied,
        "rate_hz": round(applied / duration, 1),
        "samples": len(samples),
        "jitter_rms_deg": round(math.sqrt(sum(r * r for r in residuals) / max(1, len(residuals))), 3),
        "jitter_max_deg": round(max(residuals) if residuals else 0, 3),
        "delta_std_deg": round(statistics.pstdev(deltas), 3) if len(deltas) > 2 else 0,
        "fps_editor": (fps_reply.get("result") or {}).get("fps"),
    }
    out = r"G:\Проект_доработки_штатива\VPLab\debug\smooth_report.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("ИТОГ:", json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""Интеграционный тест ядра приложения на живом гимбале (без GUI).

Важно: сигналы из BLE-потока доставляются в главный поток только когда крутится
цикл событий Qt, поэтому вместо time.sleep используем pump() с processEvents().
"""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication  # noqa: E402

from feiyu_app.core.gimbal import GimbalWorker  # noqa: E402

ADDRESS = "FC:E8:C0:54:CC:E2"

app = QCoreApplication([])
worker = GimbalWorker()
received = []
devices = []
errors = []


def pump(seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


worker.stateUpdated.connect(lambda s: received.append(s))
worker.devicesFound.connect(lambda d: devices.extend(d))
worker.errorOccurred.connect(lambda e: errors.append(e))
worker.logMessage.connect(lambda m: print("LOG:", m, flush=True))

print("scan...", flush=True)
worker.scan(10.0)
for _ in range(30):
    pump(1.0)
    if devices:
        break

print("devices:", devices, flush=True)
print("connect...", flush=True)
worker.connect(devices[0]["address"] if devices else ADDRESS)
for _ in range(45):
    pump(1.0)
    if received:
        break

if not received:
    print("НЕТ ТЕЛЕМЕТРИИ", flush=True)
    print("errors:", errors, flush=True)
    raise SystemExit(1)

st = received[-1]
print(f"state: pan={st.pan:.2f} tilt={st.tilt:.2f} roll={st.roll:.2f} "
      f"mode={st.mode} task={st.task} frames={st.frames} bad_crc={st.bad_crc}", flush=True)

print("mode -> PTF", flush=True)
worker.set_mode("PTF")
pump(3.0)
print(f"mode now: {received[-1].mode}", flush=True)

print("move pan +3 deg @4 deg/s", flush=True)
start_pan = received[-1].pan
worker.move(3, 0, 4)
for _ in range(20):
    pump(1.0)
    if abs(received[-1].pan - start_pan) > 2.5:
        break
print(f"pan after: {received[-1].pan:.2f}", flush=True)

print("move back -3", flush=True)
worker.move(-3, 0, 4)
pump(12.0)
print(f"pan final: {received[-1].pan:.2f} frames={received[-1].frames} bad_crc={received[-1].bad_crc}",
      flush=True)

worker.set_mode("PF")
pump(2.0)
worker.disconnect()
pump(2.0)
print("OK", flush=True)

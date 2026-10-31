# -*- coding: utf-8 -*-
"""Профиль UI: время кадра по страницам, стоимость пересборки фона, память."""
import gc
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
ROOT = Path(r"G:\Проект_доработки_штатива\SCORP-Mini-2\WindowsApp")
sys.path.insert(0, str(ROOT / "src"))

from feiyu_app.main import create_app  # noqa: E402

PAGES = {"device": 0, "control": 1, "settings": 2, "log": 3, "unreal": 4}


def pump(app, seconds=0.3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def measure_frames(app, frames=30):
    t0 = time.perf_counter()
    for _ in range(frames):
        app.processEvents()
        time.sleep(0.001)
    return (time.perf_counter() - t0) / frames * 1000.0


def main() -> int:
    t_start = time.perf_counter()
    app, window, worker = create_app(["test"])
    window.show()
    pump(app, 0.4)
    boot_ms = (time.perf_counter() - t_start) * 1000
    print(f"старт приложения: {boot_ms:.0f} мс")

    print("\nстраница            кадр, мс   (30 кадров)")
    for name, index in PAGES.items():
        window._go(index)
        pump(app, 0.25)
        print(f"  {name:10s}        {measure_frames(app):6.2f}")

    # пересборка фона
    t0 = time.perf_counter()
    for _ in range(5):
        window._rebuild_backdrop()
    rebuild_ms = (time.perf_counter() - t0) / 5 * 1000
    print(f"\n_rebuild_backdrop(): {rebuild_ms:.0f} мс на вызов")

    # ресайз
    t0 = time.perf_counter()
    for w in (1100, 1240, 1320):
        window.resize(w, 780)
        app.processEvents()
    print(f"три ресайза: {(time.perf_counter() - t0) * 1000:.0f} мс")

    import subprocess
    try:
        out = subprocess.check_output(["tasklist", "/FI", "PID eq %d" % os.getpid(), "/FO", "CSV", "/NH"], text=True)
        parts = [p.strip('"') for p in out.strip().split('","')]
        print(f"память процесса: {parts[-1]}")
    except Exception as exc:
        print("память: неизвестно", exc)
    gc.collect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

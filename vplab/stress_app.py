# -*- coding: utf-8 -*-
"""Стресс-тест приложения: 20 минут переключений страниц, тем, параллакса.

Считает: время кадра, память, исключения, число операций.
Результат — stress_report.json + печать итога.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

ROOT = Path(r"G:\Проект_доработки_штатива\SCORP-Mini-2\WindowsApp")
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QPointF  # noqa: E402

from feiyu_app.main import create_app  # noqa: E402

MINUTES = float(os.environ.get("STRESS_MINUTES", "20"))
OUT = Path(r"G:\Проект_доработки_штатива\VPLab\debug\stress_report.json")
PAGES = (0, 1, 2, 3, 4)
THEMES = ("graphite", "porcelain", "midnight")


def rss_mb() -> float:
    try:
        import subprocess
        out = subprocess.check_output(
            ["tasklist", "/FI", f"PID eq {os.getpid()}", "/FO", "CSV", "/NH"], text=True)
        parts = [p.strip('"') for p in out.strip().split('","')]
        return float(parts[-1].replace(" ", "").replace("КБ", "").replace("K", "")) / 1024
    except Exception:
        return 0.0


def main() -> int:
    app, window, worker = create_app(["stress"])
    window.show()
    frames: list[float] = []
    errors = 0
    ops = 0
    rss_start = rss_mb()
    deadline = time.monotonic() + MINUTES * 60
    page_i = 0
    theme_i = 0
    last_report = time.monotonic()
    print(f"стресс {MINUTES:.0f} мин, старт, память {rss_start:.0f} МБ", flush=True)

    while time.monotonic() < deadline:
        t0 = time.perf_counter()
        try:
            window._go(PAGES[page_i % len(PAGES)])
            page_i += 1
            if page_i % len(PAGES) == 0:
                window.theme.update(palette=THEMES[theme_i % len(THEMES)],
                                    glass_alpha=0.42, blur=34.0, tint_strength=0.40)
                theme_i += 1
            window._parallax_target = QPointF((page_i % 7) * 2.0, (page_i % 5) * 2.0)
            window._step_parallax()
            app.processEvents()
            ops += 1
        except Exception:
            errors += 1
            traceback.print_exc()
        frames.append((time.perf_counter() - t0) * 1000.0)
        if time.monotonic() - last_report >= 60:
            last_report = time.monotonic()
            recent = frames[-600:]
            print(f"[{(deadline - time.monotonic())/60:.0f} мин до конца] "
                  f"кадр p50={statistics.median(recent):.1f} мс "
                  f"max={max(recent):.1f} мс память={rss_mb():.0f} МБ ошибок={errors}",
                  flush=True)

    report = {
        "minutes": MINUTES,
        "ops": ops,
        "errors": errors,
        "frames": len(frames),
        "frame_p50_ms": round(statistics.median(frames), 2),
        "frame_p95_ms": round(sorted(frames)[int(len(frames) * 0.95)], 2),
        "frame_max_ms": round(max(frames), 2),
        "rss_start_mb": round(rss_start),
        "rss_end_mb": round(rss_mb()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ИТОГ:", json.dumps(report, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""Смоук-тест UI без BLE: рендер всех страниц и трёх тем в PNG."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from feiyu_app.core.protocol import GimbalState  # noqa: E402
from feiyu_app.main import create_app  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)


def pump(app, seconds: float = 0.45) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.016)


def main() -> int:
    app, window, worker = create_app(["test"])
    theme = window.theme
    window.show()
    app.processEvents()

    state = GimbalState(pan=-12.4, tilt=6.8, roll=-1.2, mode=1, task=7,
                        strengths=(12, 10, 14), peripherals=0x2024, frames=123)
    window._on_state(state)
    app.processEvents()

    for palette in ("graphite", "porcelain", "midnight"):
        theme.update(palette=palette, glass_alpha=0.42, blur=34.0, tint_strength=0.40)
        app.processEvents()
        window._rebuild_backdrop()
        app.processEvents()
        for name, index in (("control", 1), ("settings", 2), ("device", 0), ("log", 3), ("unreal", 4)):
            window._go(index)
            pump(app, 0.5)
            shot = OUT / f"{palette}-{name}.png"
            window.grab().save(str(shot))
            print(f"saved {shot}", flush=True)

    print("smoke test ok")
    app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

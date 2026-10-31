# -*- coding: utf-8 -*-
"""Live-панель отладки моста: углы, задержка, частота, дрожание.

Читает G:\\...\\VPLab\\debug\\status.json (пишет мост) 10 раз в секунду.
Запуск: python vp_debug_dashboard.py [--top]
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QGridLayout, QLabel, QVBoxLayout, QWidget)

def _status_path() -> Path:
    """VPLAB_STATUS → VPLAB_DEBUG_DIR/status.json → старый путь автора → ~/VPLab/debug."""
    explicit = os.environ.get("VPLAB_STATUS")
    if explicit:
        return Path(explicit)
    base = os.environ.get("VPLAB_DEBUG_DIR")
    if not base:
        legacy = r"G:\Проект_доработки_штатива\VPLab\debug"
        base = legacy if os.path.isdir(legacy) else str(Path.home() / "VPLab" / "debug")
    return Path(base) / "status.json"


STATUS = _status_path()

BG = "#0e1116"
CARD = "#161b22"
FG = "#e6edf3"
DIM = "#8b98a5"
ACCENT = "#4cc2ff"
WARN = "#ffb454"
BAD = "#ff6b6b"
GOOD = "#5ddc8a"


class Spark(QWidget):
    """Мини-график истории значений."""

    def __init__(self, title: str, color: str, scale: float, unit: str,
                 signed: bool = False) -> None:
        super().__init__()
        self.title = title
        self.color = QColor(color)
        self.scale = scale
        self.unit = unit
        self.signed = signed
        self.values: deque[float] = deque(maxlen=240)
        self.setMinimumHeight(90)

    def push(self, value: float) -> None:
        self.values.append(value)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(CARD))
        p.setPen(QColor(DIM))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(8, 14, self.title)
        if len(self.values) > 1:
            w, h = self.width() - 16, self.height() - 26
            if self.signed:
                peak = max(self.scale / 4.0, max(abs(v) for v in self.values) * 1.15)
                zero_y = 18 + h / 2

                def to_y(v: float) -> float:
                    return zero_y - (v / peak) * (h / 2)
            else:
                peak = max(self.scale, max(self.values) * 1.15)
                zero_y = 18 + h

                def to_y(v: float) -> float:
                    return zero_y - (v / peak) * h

            p.setPen(QPen(self.color, 1.6))
            step = w / (len(self.values) - 1)
            points = [QPointF(8 + i * step, to_y(v)) for i, v in enumerate(self.values)]
            for a, b in zip(points, points[1:]):
                p.drawLine(a, b)
            if self.signed:
                p.setPen(QPen(QColor("#2a313a"), 1, Qt.DashLine))
                p.drawLine(QPointF(8, zero_y), QPointF(8 + w, zero_y))
            p.setPen(QColor(FG))
            p.drawText(self.width() - 78, 14, f"{self.values[-1]:.1f} {self.unit}")
        p.end()


class Card(QLabel):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.setStyleSheet(f"background:{CARD}; border-radius:10px; padding:10px; color:{FG};")
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setMinimumHeight(64)
        self.title = title
        self.set_value("—")

    def set_value(self, text: str, color: str = FG) -> None:
        self.setText(
            f"<div style='color:{DIM}; font-size:10pt'>{self.title}</div>"
            f"<div style='color:{color}; font-size:17pt; font-weight:600'>{text}</div>")


class Dashboard(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VPLab — отладка моста штатив → UE")
        self.setStyleSheet(f"background:{BG};")
        self.setMinimumSize(760, 620)

        self.state = Card("Состояние")
        self.angles = Card("Телеметрия → камера UE")
        self.latency = Card("Задержка телеметрия → UE")
        self.rate = Card("Частота команд")
        self.jitter = Card("Дрожание (σ за 1.5 с)")
        self.pred = Card("Предсказание")

        self.spark_lat = Spark("Задержка, мс (p50)", ACCENT, 200.0, "мс")
        self.spark_pan = Spark("Pan, °", GOOD, 90.0, "°", signed=True)
        self.spark_tilt = Spark("Tilt, °", WARN, 45.0, "°", signed=True)

        grid = QGridLayout()
        grid.setSpacing(10)
        grid.addWidget(self.state, 0, 0)
        grid.addWidget(self.angles, 0, 1)
        grid.addWidget(self.latency, 1, 0)
        grid.addWidget(self.rate, 1, 1)
        grid.addWidget(self.jitter, 2, 0)
        grid.addWidget(self.pred, 2, 1)
        grid.addWidget(self.spark_lat, 3, 0)
        grid.addWidget(self.spark_pan, 4, 0)
        grid.addWidget(self.spark_tilt, 4, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addLayout(grid)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(100)

    def refresh(self) -> None:
        try:
            data = json.loads(STATUS.read_text(encoding="utf-8"))
        except Exception:
            self.state.set_value("нет данных", WARN)
            return
        age = time.time() - float(data.get("t", 0))
        if not data.get("alive") or age > 3.0:
            self.state.set_value(f"НЕТ СИГНАЛА ({age:.1f} с)", BAD)
            return

        tele = data.get("tele", {})
        applied = data.get("applied", {})
        filt = data.get("filtered", {})
        pred = data.get("predicted", {})
        p50 = float(data.get("latency_p50_ms", 0))
        p95 = float(data.get("latency_p95_ms", 0))
        rate = float(data.get("rate_actual", 0))
        mode = "АБСОЛЮТ" if data.get("mode") == "absolute" else "НОЛЬ"

        self.state.set_value(f"РАБОТАЕТ · {mode}", GOOD)
        self.angles.set_value(
            f"pan {tele.get('pan', 0):+.2f}° → yaw {applied.get('yaw', 0):+.2f}°<br>"
            f"tilt {tele.get('tilt', 0):+.2f}° → pitch {applied.get('pitch', 0):+.2f}°")
        self.latency.set_value(f"p50 {p50:.0f} мс · p95 {p95:.0f} мс",
                               GOOD if p50 < 90 else WARN)
        self.rate.set_value(f"{rate:.1f} / {data.get('rate_target', 0):.0f} Гц",
                            GOOD if rate > 40 else WARN)
        self.jitter.set_value(
            f"pan {data.get('sigma_pan', 0):.2f}° · tilt {data.get('sigma_tilt', 0):.2f}°")
        delta_pan = pred.get("pan", 0) - filt.get("pan", 0)
        delta_tilt = pred.get("tilt", 0) - filt.get("tilt", 0)
        self.pred.set_value(f"{delta_pan:+.2f}° pan · {delta_tilt:+.2f}° tilt",
                            ACCENT if data.get("predict") else DIM)

        self.spark_lat.push(p50)
        self.spark_pan.push(float(tele.get("pan", 0)))
        self.spark_tilt.push(float(tele.get("tilt", 0)))


def main() -> int:
    app = QApplication(sys.argv)
    win = Dashboard()
    if "--top" in sys.argv:
        win.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    win.show()
    shot = None
    if "--shot" in sys.argv:
        index = sys.argv.index("--shot")
        if index + 1 < len(sys.argv):
            shot = sys.argv[index + 1]
    if shot:
        def grab() -> None:
            win.grab().save(shot)
            print(f"снимок панели: {shot}", flush=True)
            app.quit()
        QTimer.singleShot(3500, grab)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

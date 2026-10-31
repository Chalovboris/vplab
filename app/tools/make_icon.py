# -*- coding: utf-8 -*-
"""Генерация иконки приложения: стеклянный «сквиркл» с символом стабилизатора.

Запуск: python tools/make_icon.py
Результат: assets/icon.png (1024), assets/icon.ico (16…256), assets/icon_512.png
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)


def squircle(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 1024.0

    # фон-сквиркл с градиентом
    outer = QRectF(40 * s, 40 * s, 944 * s, 944 * s)
    path = squircle(outer, 260 * s)

    bg = QLinearGradient(outer.topLeft(), outer.bottomRight())
    bg.setColorAt(0.0, QColor("#12345F"))
    bg.setColorAt(0.45, QColor("#071322"))
    bg.setColorAt(1.0, QColor("#00B8E6"))
    p.fillPath(path, bg)

    # внутреннее свечение
    glow = QRadialGradient(QPointF(outer.left() + outer.width() * 0.26,
                                   outer.top() + outer.height() * 0.18),
                           outer.width() * 0.8)
    g0 = QColor("#5FD8FF")
    g0.setAlphaF(0.38)
    glow.setColorAt(0.0, g0)
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillPath(path, glow)

    # стеклянный блик сверху
    gloss = QLinearGradient(outer.topLeft(), QPointF(outer.left(), outer.top() + outer.height() * 0.5))
    gloss.setColorAt(0.0, QColor(255, 255, 255, 70))
    gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(path, gloss)

    # символ: стабилизатор — три кольца и камера
    cx, cy = size / 2, size / 2
    ring_r = 250 * s
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 60), 10 * s))
    p.drawEllipse(QPointF(cx, cy), ring_r * 1.28, ring_r * 1.28)
    p.setPen(QPen(QColor(255, 255, 255, 150), 6 * s))
    p.drawArc(QRectF(cx - ring_r * 1.05, cy - ring_r * 1.05, ring_r * 2.1, ring_r * 2.1),
              -60 * 16, 210 * 16)

    # корпус камеры
    body = QRectF(cx - 190 * s, cy - 130 * s, 380 * s, 260 * s)
    glass = QLinearGradient(body.topLeft(), body.bottomRight())
    glass.setColorAt(0.0, QColor(255, 255, 255, 235))
    glass.setColorAt(1.0, QColor(190, 226, 255, 200))
    p.setPen(QPen(QColor(255, 255, 255, 120), 6 * s))
    p.setBrush(glass)
    p.drawRoundedRect(body, 62 * s, 62 * s)

    # объектив
    lens = QRadialGradient(QPointF(cx - 20 * s, cy - 20 * s), 92 * s)
    lens.setColorAt(0.0, QColor("#39D7FF"))
    lens.setColorAt(0.65, QColor("#0E3A66"))
    lens.setColorAt(1.0, QColor("#04121F"))
    p.setBrush(lens)
    p.setPen(QPen(QColor(255, 255, 255, 170), 5 * s))
    p.drawEllipse(QPointF(cx, cy), 86 * s, 86 * s)

    # блик объектива
    spark = QRadialGradient(QPointF(cx - 34 * s, cy - 34 * s), 40 * s)
    spark.setColorAt(0.0, QColor(255, 255, 255, 240))
    spark.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(spark)
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(cx - 34 * s, cy - 34 * s), 34 * s, 34 * s)

    # кромка
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 110), 8 * s))
    p.drawPath(path)
    p.end()
    return image


def main() -> int:
    QApplication([])
    big = render(1024)
    big.save(str(ASSETS / "icon.png"))
    big.scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(
        str(ASSETS / "icon_512.png"))
    # ICO со всеми размерами через Pillow
    from PIL import Image

    png = ASSETS / "icon.png"
    img = Image.open(png).convert("RGBA")
    img.save(ASSETS / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                                         (64, 64), (128, 128), (256, 256)])
    print("saved:", ASSETS / "icon.png", ASSETS / "icon.ico")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

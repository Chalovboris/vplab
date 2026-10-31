# -*- coding: utf-8 -*-
"""Виджеты данных: индикатор положения, джойстик, слайдеры — в стеклянном стиле."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

from .theme import Appearance


class AttitudeGauge(QWidget):
    """Панорамный циферблат + шкалы наклона и крена, рисуются вручную."""

    def __init__(self, appearance: Appearance, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.appearance = appearance
        self.pan = 0.0
        self.tilt = 0.0
        self.roll = 0.0
        self.setMinimumSize(440, 250)

    def set_angles(self, pan: float, tilt: float, roll: float) -> None:
        self.pan, self.tilt, self.roll = pan, tilt, roll
        self.update()

    def set_appearance(self, appearance: Appearance) -> None:
        self.appearance = appearance
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        a = self.appearance
        accent = QColor(a.accent_color)
        text = QColor(a.p.text)
        muted = QColor(a.p.muted)
        w, h = self.width(), self.height()
        dial_r = min(h * 0.34, w * 0.22)
        cx, cy = 18 + dial_r, h * 0.44

        # циферблат
        grad = QRadialGradient(QPointF(cx - dial_r * 0.3, cy - dial_r * 0.3), dial_r * 1.6)
        inner = QColor(255, 255, 255)
        inner.setAlphaF(0.10 if a.p.is_dark else 0.55)
        grad.setColorAt(0.0, inner)
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(grad)
        painter.setPen(QPen(QColor(255, 255, 255, 38), 1.2))
        painter.drawEllipse(QPointF(cx, cy), dial_r, dial_r)

        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        for angle in range(0, 360, 15):
            rad = math.radians(angle)
            inner_r = dial_r * (0.80 if angle % 45 else 0.72)
            painter.drawLine(
                QPointF(cx + inner_r * math.sin(rad), cy - inner_r * math.cos(rad)),
                QPointF(cx + dial_r * 0.93 * math.sin(rad), cy - dial_r * 0.93 * math.cos(rad)),
            )

        rad = math.radians(self.pan)
        tip = QPointF(cx + dial_r * 0.66 * math.sin(rad), cy - dial_r * 0.66 * math.cos(rad))
        glow = QColor(accent)
        glow.setAlphaF(0.25)
        pen = QPen(glow, 7, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx, cy), tip)
        painter.setPen(QPen(accent, 2.6, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(cx, cy), tip)
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(cx, cy), 3.4, 3.4)

        painter.setPen(muted)
        painter.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
        painter.drawText(QRectF(cx - dial_r, cy + dial_r * 0.55, dial_r * 2, 16), Qt.AlignCenter, "PAN")

        # шкалы
        bar_x = cx + dial_r + 34
        bar_w = max(70, w - bar_x - 18)
        for index, (label, value, limit) in enumerate((("TILT", self.tilt, 137.0),
                                                       ("ROLL", self.roll, 40.0))):
            center_y = h * (0.30 if index == 0 else 0.70)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 22))
            painter.drawRoundedRect(QRectF(bar_x, center_y - 4, bar_w, 8), 4, 4)
            ratio = max(-1.0, min(1.0, value / limit))
            mid = bar_x + bar_w / 2
            span = bar_w / 2 * ratio
            painter.setBrush(accent if abs(value) < limit * 0.9 else QColor("#FFB020"))
            painter.drawRoundedRect(QRectF(min(mid, mid + span), center_y - 4, abs(span), 8), 4, 4)
            painter.setPen(muted)
            painter.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            painter.drawText(QRectF(bar_x, center_y - 26, 60, 18), Qt.AlignLeft, label)
            painter.setPen(text)
            painter.setFont(QFont("Segoe UI", 11, QFont.Bold))
            painter.drawText(QRectF(bar_x, center_y - 26, bar_w, 18), Qt.AlignRight, f"{value:+.1f}°")

        painter.setPen(text)
        painter.setFont(QFont("Segoe UI", 14, QFont.Bold))
        painter.drawText(QRectF(cx - dial_r, cy + dial_r + 1, dial_r * 2, 20),
                         Qt.AlignCenter, f"{self.pan:+.1f}°")


class JoystickPad(QWidget):
    """Виртуальный джойстик: тянем — задаём скорость, отпускаем — ноль."""

    moved = Signal(float, float)
    released = Signal()

    def __init__(self, appearance: Appearance, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.appearance = appearance
        self.setMinimumSize(220, 220)
        self.setMaximumSize(268, 268)
        self._dx = 0.0
        self._dy = 0.0
        self._active = False
        self.max_value = 1024

    def set_appearance(self, appearance: Appearance) -> None:
        self.appearance = appearance
        self.update()

    def _emit(self) -> None:
        self.moved.emit(-self._dx * self.max_value, -self._dy * self.max_value)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._active = True
        self._update_from(event.position())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._active:
            self._update_from(event.position())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._release()

    def _release(self) -> None:
        if not self._active and self._dx == 0.0 and self._dy == 0.0:
            return
        self._active = False
        self._dx = self._dy = 0.0
        self.update()
        self.released.emit()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._release()
        super().hideEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._release()
        super().focusOutEvent(event)

    def _update_from(self, pos: QPointF) -> None:
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 16
        dx = max(-1.0, min(1.0, (pos.x() - cx) / radius))
        dy = max(-1.0, min(1.0, (pos.y() - cy) / radius))
        length = math.hypot(dx, dy)
        if length > 1.0:
            dx, dy = dx / length, dy / length
        self._dx, self._dy = dx, dy
        self.update()
        self._emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        a = self.appearance
        accent = QColor(a.accent_color)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - 16

        disc = QRadialGradient(QPointF(cx - radius * 0.3, cy - radius * 0.35), radius * 1.7)
        top = QColor(255, 255, 255)
        top.setAlphaF(0.16 if a.p.is_dark else 0.75)
        disc.setColorAt(0.0, top)
        bottom = QColor(255, 255, 255)
        bottom.setAlphaF(0.02)
        disc.setColorAt(1.0, bottom)
        painter.setBrush(disc)
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1.2))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0, Qt.DashLine))
        painter.drawLine(QPointF(cx - radius * 0.9, cy), QPointF(cx + radius * 0.9, cy))
        painter.drawLine(QPointF(cx, cy - radius * 0.9), QPointF(cx, cy + radius * 0.9))
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        painter.drawEllipse(QPointF(cx, cy), radius * 0.42, radius * 0.42)

        knob = QPointF(cx + self._dx * radius * 0.70, cy + self._dy * radius * 0.70)
        halo = QColor(accent)
        halo.setAlphaF(0.30)
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(knob, 27, 27)
        grad = QLinearGradient(QPointF(knob.x() - 20, knob.y() - 20), QPointF(knob.x() + 20, knob.y() + 20))
        grad.setColorAt(0.0, QColor("#FFFFFF"))
        grad.setColorAt(1.0, accent)
        painter.setBrush(grad)
        painter.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
        painter.drawEllipse(knob, 21, 21)


class SliderRow(QWidget):
    """Подпись + слайдер + значение (стеклянный стиль через QSS темы)."""

    valueChanged = Signal(int)

    def __init__(self, label: str, minimum: int, maximum: int, value: int,
                 suffix: str = "", appearance: Appearance | None = None,
                 label_width: int = 200, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.appearance = appearance
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.label = QLabel(label)
        self.label.setMinimumWidth(label_width)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.value_label = QLabel(f"{value}{suffix}")
        self.value_label.setMinimumWidth(64)
        self.value_label.setObjectName("Value")
        self.value_label.setStyleSheet("font-size: 13px; font-weight: 700;")
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.suffix = suffix
        layout.addWidget(self.label)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.value_label)
        self.slider.valueChanged.connect(self._on_change)

    def _on_change(self, value: int) -> None:
        self.value_label.setText(f"{value}{self.suffix}")
        self.valueChanged.emit(value)

    def set_value(self, value: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self.value_label.setText(f"{value}{self.suffix}")

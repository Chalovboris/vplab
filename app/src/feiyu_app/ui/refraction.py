# -*- coding: utf-8 -*-
"""QGraphicsEffect с настоящей рефракцией по кромке стекла.

Идея: эффект сам рисует материал карточки в отдельный QImage (тень, фон, кольцевая
линза с масштабированием фона к центру, тонировка, блик, спекулярная кромка), затем
блитит результат и рисует поверх содержимое (детей) через drawSource().

Кэш материала пересобирается только при изменении размера, темы или параллакса.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsEffect, QWidget

from .theme import Appearance


def rounded(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


class LiquidLensEffect(QGraphicsEffect):
    """Стекло с рефракцией. Ставится на карточку; карточка сама не рисует."""

    def __init__(self, card: QWidget, appearance: Appearance, radius: float = 22.0,
                 pad: float = 10.0, band: float = 16.0) -> None:
        super().__init__(card)
        self.card = card
        self.appearance = appearance
        self.radius = radius
        self.pad = pad
        self.band = band
        self.strength = 2.2
        self.parallax = QPointF(0, 0)
        self._cache: QPixmap | None = None
        self._cache_key: tuple | None = None

    # ---------- геометрия ----------
    def glass_rect(self) -> QRectF:
        return QRectF(self.card.rect()).adjusted(self.pad, self.pad,
                                                 -self.pad, -self.pad - 3)

    def boundingRectFor(self, rect: QRectF) -> QRectF:  # noqa: N802
        return rect.adjusted(-2, -2, 2, 6)

    # ---------- материал ----------
    def _material(self) -> QPixmap:
        w = max(1, self.card.width())
        h = max(1, self.card.height())
        window = self.card.window()
        backdrop = getattr(window, "blurred_backdrop", None)
        key = (w, h, round(self.parallax.x()), round(self.parallax.y()),
               id(backdrop), hash((self.appearance.palette, self.appearance.accent,
                                   round(self.appearance.glass_alpha, 2),
                                   round(self.appearance.tint_strength, 2))))
        if self._cache is not None and self._cache_key == key:
            return self._cache

        image = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)

        glass = self.glass_rect()
        path = rounded(glass, self.radius)

        self._paint_shadow(p, glass)
        self._paint_backdrop(p, path, w, h, backdrop, window)
        self._paint_refraction(p, path, glass, w, h, backdrop, window)
        p.fillPath(path, self.appearance.base_fill())
        p.fillPath(path, self.appearance.glass_fill())
        self._paint_gloss(p, path, glass)
        self._paint_rim(p, path, glass)
        p.end()

        self._cache = QPixmap.fromImage(image)
        self._cache_key = key
        return self._cache

    def _paint_shadow(self, p: QPainter, glass: QRectF) -> None:
        base_alpha = 66 if self.appearance.p.is_dark else 36
        for i, k in enumerate((0.22, 0.36, 0.55, 0.8)):
            spread = (3 - i) * 2.4 + 1.0
            color = QColor(0, 0, 0, int(base_alpha * k))
            shadow = rounded(glass.adjusted(-spread, -spread + 5, spread, spread + 7),
                             self.radius + spread)
            p.setPen(QPen(color, 7.0))
            p.setBrush(Qt.NoBrush)
            p.drawPath(shadow)

    def _blit_backdrop(self, p: QPainter, w: int, h: int,
                       backdrop: QPixmap | None, window) -> None:
        if backdrop is None or backdrop.isNull():
            p.fillRect(QRectF(0, 0, w, h), QColor(self.appearance.p.background))
            return
        origin = self.card.mapTo(window, QPoint(0, 0))
        dx = int(round(self.parallax.x()))
        dy = int(round(self.parallax.y()))
        p.drawPixmap(0, 0, w, h, backdrop,
                     origin.x() - dx, origin.y() - dy, w, h)

    def _paint_backdrop(self, p: QPainter, path: QPainterPath, w: int, h: int,
                        backdrop: QPixmap | None, window) -> None:
        p.save()
        p.setClipPath(path)
        if backdrop is not None and not backdrop.isNull():
            self._blit_backdrop(p, w, h, backdrop, window)
        p.restore()

    def _paint_refraction(self, p: QPainter, path: QPainterPath, glass: QRectF,
                          w: int, h: int, backdrop: QPixmap | None, window) -> None:
        if backdrop is None or backdrop.isNull():
            return
        steps = 7
        band = self.band
        center = glass.center()
        p.save()
        p.setClipPath(path)
        for i in range(steps):
            outer = band * (1.0 - i / steps)
            inner = band * (1.0 - (i + 0.62) / steps)
            ring = rounded(glass.adjusted(-outer, -outer, outer, outer),
                           self.radius + outer).subtracted(
                rounded(glass.adjusted(-inner, -inner, inner, inner), self.radius + inner))
            if ring.isEmpty():
                continue
            scale = 1.0 + (self.strength * (1.0 - i / steps)) / max(glass.width(), glass.height())
            p.save()
            p.setClipPath(ring, Qt.IntersectClip)
            p.translate(center)
            p.scale(scale, scale)
            p.translate(-center)
            self._blit_backdrop(p, w, h, backdrop, window)
            p.restore()
        p.restore()

    def _paint_gloss(self, p: QPainter, path: QPainterPath, glass: QRectF) -> None:
        gloss = QLinearGradient(glass.topLeft(),
                                QPointF(glass.left(), glass.top() + glass.height() * 0.55))
        top = QColor(255, 255, 255)
        top.setAlphaF(0.13 if self.appearance.p.is_dark else 0.34)
        gloss.setColorAt(0.0, top)
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillPath(path, gloss)

    def _paint_rim(self, p: QPainter, path: QPainterPath, glass: QRectF) -> None:
        a = self.appearance
        inner = rounded(glass.adjusted(1.7, 1.7, -1.7, -1.7), max(2.0, self.radius - 2))
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(inner)

        border = QLinearGradient(glass.topLeft(), glass.bottomRight())
        border.setColorAt(0.0, a.border_light(0.85))
        border.setColorAt(0.40, a.border_light(0.26))
        border.setColorAt(1.0, a.border_dark(0.60))
        p.setPen(QPen(border, 1.35))
        p.drawPath(path)

        cx = glass.center().x()
        caustic = QLinearGradient(QPointF(cx - glass.width() * 0.22, glass.top()),
                                  QPointF(cx + glass.width() * 0.22, glass.top() + 6))
        caustic.setColorAt(0.0, QColor(255, 255, 255, 0))
        caustic.setColorAt(0.5, QColor(255, 255, 255, 70 if a.p.is_dark else 130))
        caustic.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(caustic, 1.6))
        p.drawLine(QPointF(glass.left() + max(self.radius, 8), glass.top() + 0.9),
                   QPointF(glass.right() - max(self.radius, 8), glass.top() + 0.9))

    # ---------- отрисовка ----------
    def draw(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.drawPixmap(0, 0, self._material())
        self.drawSource(painter)

    # ---------- внешние обновления ----------
    def set_appearance(self, appearance: Appearance) -> None:
        self.appearance = appearance
        self._cache_key = None
        self.update()

    def set_parallax(self, dx: float, dy: float) -> None:
        if abs(self.parallax.x() - dx) < 0.9 and abs(self.parallax.y() - dy) < 0.9:
            return
        self.parallax = QPointF(dx, dy)
        self.update()

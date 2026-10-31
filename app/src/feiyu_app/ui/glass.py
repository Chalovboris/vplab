# -*- coding: utf-8 -*-
"""Стеклянные компоненты: карточки с размытием фона, анимированные переключатели,
сегментированный контрол, плавные переходы страниц и векторные иконки."""
from __future__ import annotations

import math

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .theme import Appearance

RADIUS_CARD = 22
RADIUS_INNER = 15


def rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


class Backdrop(QWidget):
    """Фон: глубокий градиент + крупные цветовые пятна (их и размывает стекло)."""

    def __init__(self, appearance: Appearance, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.appearance = appearance
        self.setAttribute(Qt.WA_StyledBackground, False)
        self._cache: QPixmap | None = None
        self.offset = QPointF(0, 0)

    def set_offset(self, dx: float, dy: float) -> None:
        if abs(self.offset.x() - dx) < 0.05 and abs(self.offset.y() - dy) < 0.05:
            return
        self.offset = QPointF(dx, dy)
        self._cache = None
        self.update()

    def set_appearance(self, appearance: Appearance) -> None:
        self.appearance = appearance
        self._cache = None
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._cache = None
        super().resizeEvent(event)

    def render_scene(self) -> QPixmap:
        if self._cache is not None and self._cache.size() == self.size():
            return self._cache
        w, h = max(1, self.width()), max(1, self.height())
        pm = QPixmap(w, h)
        pm.fill(QColor(self.appearance.p.background))
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        blobs = self.appearance.p.blobs
        positions = ((0.12, 0.10, 0.55), (0.92, 0.22, 0.50), (0.55, 0.98, 0.60))
        ox, oy = self.offset.x(), self.offset.y()
        for color_hex, (fx, fy, fr) in zip(blobs, positions):
            color = QColor(color_hex)
            radius = max(w, h) * fr
            center = QPointF(w * fx + ox, h * fy + oy)
            grad = QRadialGradient(center, radius)
            c0 = QColor(color)
            c0.setAlphaF(0.38 if self.appearance.p.is_dark else 0.62)
            c1 = QColor(color)
            c1.setAlphaF(0.0)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(1.0, c1)
            painter.setBrush(grad)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(center, radius, radius)
        painter.end()
        self._cache = pm
        return pm

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.render_scene())


def blur_pixmap(source: QPixmap, radius: float) -> QPixmap:
    """Размытие через QGraphicsBlurEffect (один раз на кадр, результат кэшируется)."""
    from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

    if radius <= 0.5 or source.isNull():
        return source
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(source)
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    out = QPixmap(source.size())
    out.fill(Qt.transparent)
    painter = QPainter(out)
    scene.render(painter, QRectF(out.rect()), QRectF(source.rect()))
    painter.end()
    return out


class GlassCard(QFrame):
    """Карточка Liquid Glass. Материал и рефракцию рисует LiquidLensEffect."""

    PAD = 10

    def __init__(self, title: str, appearance: Appearance, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from .refraction import LiquidLensEffect

        self.appearance = appearance
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18 + self.PAD, 16 + self.PAD,
                                       18 + self.PAD, 18 + self.PAD)
        self.layout.setSpacing(11)
        self.title = QLabel(title.upper())
        self.title.setObjectName("CardTitle")
        self.layout.addWidget(self.title)
        self.effect = LiquidLensEffect(self, appearance, RADIUS_CARD, self.PAD)
        self.setGraphicsEffect(self.effect)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def add(self, widget: QWidget) -> QWidget:
        self.layout.addWidget(widget)
        return widget

    def set_appearance(self, appearance: Appearance) -> None:
        self.appearance = appearance
        self.effect.set_appearance(appearance)

    def set_parallax(self, dx: float, dy: float) -> None:
        self.effect.set_parallax(dx, dy)

    def paintEvent(self, event) -> None:  # noqa: N802
        # всё рисует QGraphicsEffect (рефракция + материал), сам виджет прозрачный
        return

    def _legacy_paint(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        glass_rect = outer.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD - 3)
        path = rounded_path(glass_rect, RADIUS_CARD)

        # мягкая тень в поле PAD (внутри виджета, без QGraphicsEffect)
        shadow_color = QColor(0, 0, 0, 70 if self.appearance.p.is_dark else 40)
        for i, alpha in enumerate((10, 14, 20, 26)):
            spread = (4 - i) * 2.0
            sc = QColor(shadow_color)
            sc.setAlpha(alpha)
            shadow_path = rounded_path(glass_rect.adjusted(-spread, -spread + 6,
                                                           spread, spread + 8),
                                       RADIUS_CARD + spread)
            painter.setPen(QPen(sc, 6.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(shadow_path)

        window = self.window()
        blurred = getattr(window, "blurred_backdrop", None)
        if blurred is not None and not blurred.isNull():
            offset = self.mapTo(window, QPoint(int(self.PAD), int(self.PAD)))
            painter.save()
            painter.setClipPath(path)
            painter.drawPixmap(0, 0, self.width(), self.height(), blurred,
                               offset.x(), offset.y(), self.width(), self.height())
            painter.restore()
        else:
            painter.fillPath(path, QColor(self.appearance.p.background))

        painter.fillPath(path, self.appearance.base_fill())
        painter.fillPath(path, self.appearance.glass_fill())

        # блик сверху
        gloss = QLinearGradient(glass_rect.topLeft(),
                                QPointF(glass_rect.left(), glass_rect.top() + glass_rect.height() * 0.55))
        c = QColor(255, 255, 255)
        c.setAlphaF(0.12 if self.appearance.p.is_dark else 0.34)
        gloss.setColorAt(0.0, c)
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, gloss)

        # линза: тонкое светлое кольцо внутри кромки
        lens = rounded_path(glass_rect.adjusted(1.8, 1.8, -1.8, -1.8), RADIUS_CARD - 2)
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(lens)

        # спекулярная кромка (ярче сверху-слева — как отражение источника света)
        border = QLinearGradient(glass_rect.topLeft(), glass_rect.bottomRight())
        border.setColorAt(0.0, self.appearance.border_light(0.80))
        border.setColorAt(0.42, self.appearance.border_light(0.22))
        border.setColorAt(1.0, self.appearance.border_dark(0.55))
        painter.setPen(QPen(border, 1.3))
        painter.drawPath(path)


class GlassPanel(QWidget):
    """Стеклянная панель без заголовка — для сайдбара и группировки."""

    def __init__(self, appearance: Appearance, radius: float = 24.0,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from .refraction import LiquidLensEffect

        self.appearance = appearance
        self.radius = radius
        self.effect = LiquidLensEffect(self, appearance, radius, pad=4.0, band=20.0)
        self.setGraphicsEffect(self.effect)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def set_appearance(self, appearance: Appearance) -> None:
        self.appearance = appearance
        self.effect.set_appearance(appearance)

    def set_parallax(self, dx: float, dy: float) -> None:
        self.effect.set_parallax(dx, dy)

    def paintEvent(self, event) -> None:  # noqa: N802
        return

    def _legacy_paint(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        path = rounded_path(rect, self.radius)

        window = self.window()
        blurred = getattr(window, "blurred_backdrop", None)
        if blurred is not None and not blurred.isNull():
            painter.save()
            painter.setClipPath(path)
            painter.drawPixmap(self.mapTo(window, QPoint(0, 0)), blurred)
            painter.restore()
        else:
            painter.fillPath(path, QColor(self.appearance.p.background))

        painter.fillPath(path, self.appearance.base_fill())
        painter.fillPath(path, self.appearance.glass_fill())

        gloss = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + rect.height() * 0.5))
        c = QColor(255, 255, 255)
        c.setAlphaF(0.10 if self.appearance.p.is_dark else 0.30)
        gloss.setColorAt(0.0, c)
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, gloss)

        border = QLinearGradient(rect.topLeft(), rect.bottomRight())
        border.setColorAt(0.0, self.appearance.border_light(0.70))
        border.setColorAt(0.5, self.appearance.border_light(0.16))
        border.setColorAt(1.0, self.appearance.border_dark(0.45))
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)


class AnimatedSwitch(QWidget):
    """Переключатель с пружинной анимацией ручки."""

    toggled = Signal(bool)

    def __init__(self, appearance: Appearance, checked: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.appearance = appearance
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(50, 28)
        self.setCursor(Qt.PointingHandCursor)
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.OutBack)

    def get_knob(self) -> float:
        return self._pos

    def set_knob(self, value: float) -> None:
        self._pos = value
        self.update()

    knob = Property(float, get_knob, set_knob)

    def isChecked(self) -> bool:  # noqa: N802
        return self._checked

    def setChecked(self, checked: bool, animate: bool = True) -> None:  # noqa: N802
        if self._checked == checked:
            return
        self._checked = checked
        if animate and self.appearance.animations:
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(1.0 if checked else 0.0)
            self._anim.start()
        else:
            self.set_knob(1.0 if checked else 0.0)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.setChecked(not self._checked)
            self.toggled.emit(self._checked)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        track = rounded_path(rect, rect.height() / 2)
        accent = QColor(self.appearance.accent_color)
        off = QColor(255, 255, 255, 26)
        blend = QColor(
            int(off.red() + (accent.red() - off.red()) * self._pos),
            int(off.green() + (accent.green() - off.green()) * self._pos),
            int(off.blue() + (accent.blue() - off.blue()) * self._pos),
            60 + int(150 * self._pos),
        )
        painter.fillPath(track, blend)
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1.0))
        painter.drawPath(track)

        d = rect.height() - 6
        x = rect.left() + 3 + (rect.width() - d - 6) * self._pos
        knob_rect = QRectF(x, rect.top() + 3, d, d)
        grad = QLinearGradient(knob_rect.topLeft(), knob_rect.bottomRight())
        grad.setColorAt(0.0, QColor("#FFFFFF"))
        grad.setColorAt(1.0, QColor("#DCE7F2"))
        painter.setBrush(grad)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1.0))
        painter.drawEllipse(knob_rect)


class SegmentedControl(QWidget):
    """Сегментированный переключатель с анимированной «таблеткой»."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], appearance: Appearance,
                 current: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.options = options
        self.appearance = appearance
        self.current = current or options[0][0]
        self.setFixedHeight(38)
        self.setCursor(Qt.PointingHandCursor)
        self._index = next((i for i, (k, _) in enumerate(options) if k == self.current), 0)
        self._pos = float(self._index)
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_pos(self) -> float:
        return self._pos

    def set_pos(self, value: float) -> None:
        self._pos = value
        self.update()

    pos = Property(float, get_pos, set_pos)

    def select(self, key: str) -> None:
        index = next((i for i, (k, _) in enumerate(self.options) if k == key), 0)
        if index == self._index and abs(self._pos - index) < 0.01:
            return
        self._index = index
        self.current = key
        if self.appearance.animations:
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(float(index))
            self._anim.start()
        else:
            self.set_pos(float(index))
        self.changed.emit(key)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        n = len(self.options)
        index = min(n - 1, max(0, int(event.position().x() / max(1, self.width()) * n)))
        self.select(self.options[index][0])

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.fillPath(rounded_path(rect, rect.height() / 2), QColor(255, 255, 255, 18))
        painter.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        painter.drawPath(rounded_path(rect, rect.height() / 2))

        n = len(self.options)
        seg_w = rect.width() / n
        pill = QRectF(rect.left() + seg_w * self._pos + 3, rect.top() + 3,
                      seg_w - 6, rect.height() - 6)
        accent = QColor(self.appearance.accent_color)
        accent.setAlphaF(0.30)
        painter.setBrush(accent)
        painter.setPen(QPen(QColor(self.appearance.accent_color), 1.0))
        painter.drawPath(rounded_path(pill, pill.height() / 2))

        painter.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        for i, (_, label) in enumerate(self.options):
            cell = QRectF(rect.left() + seg_w * i, rect.top(), seg_w, rect.height())
            active = abs(self._pos - i) < 0.5
            painter.setPen(QColor(self.appearance.accent_color if active
                                  else self.appearance.p.muted))
            painter.drawText(cell, Qt.AlignCenter, label)


class FadeStack(QStackedWidget):
    """Смена страниц с плавным проявлением и лёгким сдвигом."""

    def __init__(self, appearance: Appearance, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.appearance = appearance
        self._anim: QPropertyAnimation | None = None

    def fade_to(self, index: int) -> None:
        if index == self.currentIndex():
            return
        self.setCurrentIndex(index)
        page = self.currentWidget()
        if page is None:
            return
        if not self.appearance.animations:
            page.setGraphicsEffect(None)
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(self.appearance.animation_ms)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        self._anim = anim
        anim.start()


def draw_icon(painter: QPainter, key: str, rect: QRectF, color: QColor) -> None:
    """Простые векторные иконки в стиле SF Symbols (линии 1.6 px, скругления)."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(color, 1.6)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    r = rect.adjusted(3, 3, -3, -3)
    cx, cy = r.center().x(), r.center().y()

    if key == "device":
        painter.drawRoundedRect(QRectF(r.left(), r.top() + r.height() * 0.18,
                                       r.width(), r.height() * 0.64), 5, 5)
        painter.drawEllipse(QPointF(cx, r.top() + r.height() * 0.82), 1.4, 1.4)
    elif key == "control":
        painter.drawEllipse(QPointF(cx, cy), r.width() * 0.32, r.width() * 0.32)
        painter.drawLine(QPointF(cx, cy), QPointF(cx + r.width() * 0.22, cy - r.height() * 0.22))
        painter.drawEllipse(QPointF(cx, cy), 1.6, 1.6)
    elif key == "settings":
        for i, fy in enumerate((0.25, 0.5, 0.75)):
            y = r.top() + r.height() * fy
            painter.drawLine(QPointF(r.left() + r.width() * 0.08, y),
                             QPointF(r.right() - r.width() * 0.08, y))
            x = r.left() + r.width() * (0.3 if i != 1 else 0.62)
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(x, y), 2.2, 2.2)
            painter.setBrush(Qt.NoBrush)
    elif key == "log":
        for fy in (0.28, 0.5, 0.72):
            y = r.top() + r.height() * fy
            painter.drawLine(QPointF(r.left() + r.width() * 0.08, y),
                             QPointF(r.right() - r.width() * (0.28 if fy < 0.6 else 0.45), y))
    painter.restore()


class NavItem(QWidget):
    """Пункт меню с иконкой, подписью и плавной подсветкой при наведении."""

    clicked = Signal()

    def __init__(self, key: str, label: str, appearance: Appearance,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.label = label
        self.appearance = appearance
        self._checked = False
        self._hover = 0.0
        self.setFixedHeight(46)
        self.setCursor(Qt.PointingHandCursor)
        self._hover_anim = QPropertyAnimation(self, b"hover", self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_hover(self) -> float:
        return self._hover

    def set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    hover = Property(float, get_hover, set_hover)

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        self._checked = checked
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        if self.appearance.animations:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover)
            self._hover_anim.setEndValue(1.0)
            self._hover_anim.start()
        else:
            self.set_hover(1.0)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.appearance.animations:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover)
            self._hover_anim.setEndValue(0.0)
            self._hover_anim.start()
        else:
            self.set_hover(0.0)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        accent = QColor(self.appearance.accent_color)
        text_color = QColor(accent if self._checked else self.appearance.p.muted)
        if self._checked:
            bg = QColor(accent)
            bg.setAlphaF(0.16)
            painter.fillPath(rounded_path(rect, 13), bg)
        elif self._hover > 0.01:
            bg = QColor(255, 255, 255)
            bg.setAlphaF(0.05 * self._hover)
            painter.fillPath(rounded_path(rect, 13), bg)

        icon_rect = QRectF(rect.left() + 12, rect.top() + (rect.height() - 20) / 2, 20, 20)
        draw_icon(painter, self.key, icon_rect, text_color)
        painter.setPen(text_color)
        font = QFont("Segoe UI", 10)
        font.setWeight(QFont.DemiBold if self._checked else QFont.Normal)
        painter.setFont(font)
        painter.drawText(QRectF(icon_rect.right() + 12, rect.top(), rect.width() - 60, rect.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, self.label)
        if self._checked:
            bar = QRectF(rect.left() + 2, rect.top() + 12, 3, rect.height() - 24)
            painter.setBrush(accent)
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(bar, 1.5, 1.5)

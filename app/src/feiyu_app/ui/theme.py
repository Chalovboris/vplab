# -*- coding: utf-8 -*-
"""Движок оформления: палитры, акценты, прозрачность, размытие, сохранение настроек.

Принципы Liquid Glass (WWDC25), реализованные здесь:
  1. слой размытия фона (backdrop blur) + лёгкая тонировка;
  2. спекулярная кромка: светлая сверху-слева, тёмная снизу-справа;
  3. внутренняя подсветка верхней трети («стеклянный блик»);
  4. «линза» по краям — тонкое световое кольцо под кромкой;
  5. концентрические радиусы (карточка → вложенный элемент);
  6. мягкая тень под слоем, чтобы стекло «висело» над фоном.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QColor


@dataclass(frozen=True)
class Palette:
    key: str
    title: str
    background: str
    blobs: tuple[str, str, str]
    text: str
    muted: str
    glass_tint: str          # базовый цвет тонировки стекла
    glass_alpha: float       # прозрачность тонировки по умолчанию
    border_light: str
    border_dark: str
    is_dark: bool
    glass_base: str = "#0C1520"   # подложка стекла (для контраста текста)
    glass_base_alpha: float = 0.58


PALETTES: dict[str, Palette] = {
    "graphite": Palette(
        key="graphite", title="Графит",
        background="#080B10",
        blobs=("#1F6BFF", "#00D4FF", "#7C5CFF"),
        text="#F4F9FD", muted="#9BB2C6",
        glass_tint="#FFFFFF", glass_alpha=0.10,
        border_light="#FFFFFF", border_dark="#000000",
        is_dark=True, glass_base="#0B1118", glass_base_alpha=0.62,
    ),
    "porcelain": Palette(
        key="porcelain", title="Фарфор",
        background="#E6ECF5",
        blobs=("#9CC4FF", "#FFD3E8", "#A8F0DC"),
        text="#0B1620", muted="#54697D",
        glass_tint="#FFFFFF", glass_alpha=0.62,
        border_light="#FFFFFF", border_dark="#8FA3B6",
        is_dark=False, glass_base="#FFFFFF", glass_base_alpha=0.62,
    ),
    "midnight": Palette(
        key="midnight", title="Полночь",
        background="#04070F",
        blobs=("#0B5CFF", "#00E5FF", "#8A2BFF"),
        text="#ECF4FF", muted="#8AA0C0",
        glass_tint="#8FD4FF", glass_alpha=0.12,
        border_light="#D6F1FF", border_dark="#01060E",
        is_dark=True, glass_base="#060C18", glass_base_alpha=0.66,
    ),
}

ACCENTS: dict[str, tuple[str, str]] = {
    "azure": ("#2BB3F3", "Лазурь"),
    "violet": ("#8B6CFF", "Фиалка"),
    "mint": ("#34D399", "Мята"),
    "amber": ("#FFB020", "Янтарь"),
    "rose": ("#FF5C8A", "Роза"),
}


@dataclass
class Appearance:
    palette: str = "graphite"
    accent: str = "azure"
    glass_alpha: float = 0.42      # прозрачность стекла 0.10…0.90 (что видно сквозь)
    blur: float = 48.0             # радиус размытия фона, px
    tint_strength: float = 0.30    # сила тонировки акцентом 0…1
    animations: bool = True
    animation_ms: int = 240

    # ---- производные цвета ----
    @property
    def p(self) -> Palette:
        return PALETTES.get(self.palette, PALETTES["graphite"])

    @property
    def accent_color(self) -> str:
        return ACCENTS.get(self.accent, ACCENTS["azure"])[0]

    @property
    def accent_title(self) -> str:
        return ACCENTS.get(self.accent, ACCENTS["azure"])[1]

    def glass_fill(self) -> QColor:
        """Тонировка стекла акцентом (тонкий слой поверх подложки)."""
        tint = QColor(self.accent_color)
        alpha = 0.06 + self.tint_strength * 0.18
        tint.setAlphaF(alpha)
        return tint

    def base_fill(self) -> QColor:
        """Подложка стекла: чем выше прозрачность, тем плотнее подложка ради контраста текста."""
        alpha = 1.0 - self.glass_alpha
        alpha = max(0.24, min(0.95, alpha))
        color = QColor(self.p.glass_base)
        color.setAlphaF(alpha)
        return color

    def border_light(self, alpha: float = 0.55) -> QColor:
        c = QColor(self.p.border_light)
        c.setAlphaF(alpha)
        return c

    def border_dark(self, alpha: float = 0.35) -> QColor:
        c = QColor(self.p.border_dark)
        c.setAlphaF(alpha)
        return c


class ThemeManager(QObject):
    """Хранит Appearance, сохраняет в QSettings и оповещает UI."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("SCORP-Mini2", "FeiyuGIMBAL")
        self.appearance = Appearance()
        self.load()

    def load(self) -> None:
        s = self.settings
        a = self.appearance
        a.palette = str(s.value("appearance/palette", a.palette))
        a.accent = str(s.value("appearance/accent", a.accent))
        a.glass_alpha = float(s.value("appearance/glass_alpha", a.glass_alpha))
        a.blur = float(s.value("appearance/blur", a.blur))
        a.tint_strength = float(s.value("appearance/tint", a.tint_strength))
        a.animations = str(s.value("appearance/animations", "true")).lower() == "true"
        a.animation_ms = int(s.value("appearance/animation_ms", a.animation_ms))

    def save(self) -> None:
        s = self.settings
        a = self.appearance
        s.setValue("appearance/palette", a.palette)
        s.setValue("appearance/accent", a.accent)
        s.setValue("appearance/glass_alpha", a.glass_alpha)
        s.setValue("appearance/blur", a.blur)
        s.setValue("appearance/tint", a.tint_strength)
        s.setValue("appearance/animations", "true" if a.animations else "false")
        s.setValue("appearance/animation_ms", a.animation_ms)

    def update(self, **kwargs) -> None:
        for key, value in kwargs.items():
            setattr(self.appearance, key, value)
        self.save()
        self.changed.emit()

    def stylesheet(self) -> str:
        a = self.appearance
        p = a.p
        accent = a.accent_color
        text = p.text
        muted = p.muted
        return f"""
QWidget {{
    background: transparent;
    color: {text};
    font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QMainWindow, QWidget#Root {{ background: {p.background}; }}

QLabel#Logo {{
    color: {accent};
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 2px;
}}
QLabel#PageTitle {{ font-size: 24px; font-weight: 700; letter-spacing: 0.2px; }}
QLabel#PageSubtitle {{ color: {muted}; font-size: 12px; }}
QLabel#CardTitle {{
    color: {muted};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.6px;
}}
QLabel#Chip {{
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 11px;
    padding: 5px 11px;
    color: {muted};
    font-size: 11px;
}}
QLabel#Value {{ color: {accent}; font-size: 22px; font-weight: 700; }}

QPushButton {{
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.14);
    border-radius: 13px;
    padding: 9px 18px;
    color: {text};
}}
QPushButton:hover {{ background: rgba(255,255,255,0.11); }}
QPushButton:pressed {{ background: rgba(255,255,255,0.04); }}
QPushButton:disabled {{ color: {muted}; border-color: rgba(255,255,255,0.06); }}

QPushButton#Primary {{
    background: {accent};
    border: none;
    color: #05121A;
    font-weight: 700;
}}
QPushButton#Primary:hover {{ background: {QColor(accent).lighter(112).name()}; }}
QPushButton#Primary:disabled {{ background: rgba(255,255,255,0.10); color: {muted}; }}

QPushButton#Danger {{
    background: rgba(242,95,92,0.10);
    border: 1px solid rgba(242,95,92,0.45);
    color: #FF8B88;
}}
QPushButton#Danger:hover {{ background: rgba(242,95,92,0.18); }}

QPushButton#Nav {{
    background: transparent;
    border: none;
    border-radius: 13px;
    padding: 11px 14px;
    text-align: left;
    color: {muted};
    font-size: 13px;
}}
QPushButton#Nav:hover {{ background: rgba(255,255,255,0.05); color: {text}; }}
QPushButton#Nav:checked {{ color: {accent}; font-weight: 600; }}

QPushButton#Mode {{
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 15px;
    padding: 12px 8px;
    font-size: 12px;
}}
QPushButton#Mode:hover {{ background: rgba(255,255,255,0.09); }}
QPushButton#Mode:checked {{
    background: {QColor(accent).name()}22;
    border: 1px solid {accent};
    color: {accent};
    font-weight: 700;
}}

QListWidget {{
    background: rgba(255,255,255,0.04);
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 16px;
    padding: 6px;
}}
QListWidget::item {{ padding: 12px 12px; border-radius: 12px; color: {text}; }}
QListWidget::item:selected {{ background: {QColor(accent).name()}26; color: {accent}; }}

QSlider::groove:horizontal {{ height: 5px; background: rgba(255,255,255,0.12); border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: {text};
    width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
}}

QPlainTextEdit {{
    background: rgba(0,0,0,{0.28 if p.is_dark else 0.06});
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 14px;
    padding: 10px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    color: {text};
}}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.16); border-radius: 4px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QCheckBox {{ color: {text}; spacing: 8px; }}
"""

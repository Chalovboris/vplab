# -*- coding: utf-8 -*-
"""Главное окно: стеклянный сайдбар, анимированные переходы, живой фон."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from ..core.protocol import FOLLOW_MODES_RU
from .glass import Backdrop, FadeStack, GlassCard, GlassPanel, NavItem, blur_pixmap
from .pages import ControlPage, DevicePage, LogPage, SettingsPage
from .unreal_page import UnrealPage
from .theme import ThemeManager

TITLES = ("Устройство", "Управление", "Настройки", "Журнал", "Unreal")
PARALLAX_MAX = 18.0   # максимальный сдвиг фона за курсором, px


class MainWindow(QMainWindow):
    def __init__(self, worker, theme: ThemeManager) -> None:
        super().__init__()
        self.worker = worker
        self.theme = theme
        self.blurred_backdrop: QPixmap | None = None

        self.setWindowTitle("Feiyu GIMBAL — SCORP-Mini 2")
        self.resize(1240, 800)
        self.setMinimumSize(1060, 700)

        # параллакс фона за курсором
        self._parallax = QPointF(0.0, 0.0)
        self._parallax_target = QPointF(0.0, 0.0)
        self._parallax_timer = QTimer(self)
        self._parallax_timer.setInterval(16)
        self._parallax_timer.timeout.connect(self._step_parallax)
        self._parallax_timer.start()
        # пересборка фона — с задержкой, чтобы ресайз не дёргался
        self._backdrop_key: tuple | None = None
        self._backdrop_timer = QTimer(self)
        self._backdrop_timer.setSingleShot(True)
        self._backdrop_timer.setInterval(120)
        self._backdrop_timer.timeout.connect(self._rebuild_backdrop)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        self.backdrop = Backdrop(theme.appearance)
        self.setCentralWidget(self.backdrop)

        root = QHBoxLayout(self.backdrop)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(16)

        # ---------- сайдбар ----------
        self.sidebar = GlassPanel(theme.appearance, radius=26.0)
        self.sidebar.setFixedWidth(236)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(14, 18, 14, 14)
        side.setSpacing(6)
        logo = QLabel("FEIYU\nGIMBAL")
        logo.setObjectName("Logo")
        side.addWidget(logo)
        caption = QLabel("SCORP-Mini 2 · Windows")
        caption.setStyleSheet(f"color: {theme.appearance.p.muted}; font-size: 11px;")
        self.caption = caption
        side.addWidget(caption)
        side.addSpacing(18)

        self.nav_items: list[NavItem] = []
        for index, (key, title) in enumerate((("device", "Устройство"), ("control", "Управление"),
                                              ("settings", "Настройки"), ("log", "Журнал"),
                                              ("unreal", "Unreal"))):
            item = NavItem(key, title, theme.appearance)
            item.clicked.connect(lambda i=index: self._go(i))
            item.setChecked(index == 1)
            side.addWidget(item)
            self.nav_items.append(item)
        side.addStretch(1)

        self.conn_label = QLabel("●  Нет соединения")
        self.conn_label.setStyleSheet(f"color: {theme.appearance.p.muted}; font-size: 11px;")
        side.addWidget(self.conn_label)
        version = QLabel("v1.1.0 · протокол AK")
        version.setStyleSheet(f"color: {theme.appearance.p.muted}; font-size: 10px;")
        side.addWidget(version)
        root.addWidget(self.sidebar)

        # ---------- контент ----------
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(10)

        header = QHBoxLayout()
        self.header_title = QLabel("Управление")
        self.header_title.setStyleSheet("font-size: 12px; font-weight: 600;")
        self.header_chip = QLabel("—")
        self.header_chip.setObjectName("Chip")
        self.header_chip.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.addWidget(self.header_title)
        header.addStretch(1)
        header.addWidget(self.header_chip)
        layout.addLayout(header)

        self.stack = FadeStack(theme.appearance)
        self.device_page = DevicePage(worker, theme)
        self.control_page = ControlPage(worker, theme)
        self.settings_page = SettingsPage(worker, theme)
        self.log_page = LogPage(worker, theme)
        self.unreal_page = UnrealPage(worker, theme)
        for page in (self.device_page, self.control_page, self.settings_page, self.log_page,
                     self.unreal_page):
            self.stack.addWidget(page)
        self.stack.setCurrentIndex(1)
        layout.addWidget(self.stack, 1)
        root.addWidget(content, 1)

        # ---------- сигналы ----------
        worker.stateUpdated.connect(self._on_state)
        worker.devicesFound.connect(self.device_page.set_devices)
        worker.connectionChanged.connect(self._on_connection)
        worker.logMessage.connect(self.log_page.append)
        worker.errorOccurred.connect(self._on_error)
        theme.changed.connect(self._on_theme_changed)
        self.settings_page.sync_from_theme()

    # ---------------- фон ----------------
    def _rebuild_backdrop(self) -> None:
        key = (self.width(), self.height(), id(self.theme.appearance.p), self.theme.appearance.blur)
        if key == self._backdrop_key and self.blurred_backdrop is not None:
            return
        self._backdrop_key = key
        scene = self.backdrop.render_scene()
        radius = self.theme.appearance.blur
        self.blurred_backdrop = blur_pixmap(scene, radius)
        for page in (self.device_page, self.control_page, self.settings_page, self.log_page,
                     self.unreal_page):
            page.update()

    # ---------------- параллакс ----------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        try:
            if (event.type() == QEvent.MouseMove and isinstance(event, QMouseEvent)
                    and self.isVisible() and self.theme.appearance.animations):
                local = self.mapFromGlobal(event.globalPosition().toPoint())
                nx = max(-1.0, min(1.0, (local.x() / max(1, self.width()) - 0.5) * 2.0))
                ny = max(-1.0, min(1.0, (local.y() / max(1, self.height()) - 0.5) * 2.0))
                self._parallax_target = QPointF(nx * PARALLAX_MAX, ny * PARALLAX_MAX * 0.7)
        except (RuntimeError, AttributeError):
            # окно/объекты уже уничтожаются — молча игнорируем
            return False
        return False

    def _step_parallax(self) -> None:
        dx = self._parallax_target.x() - self._parallax.x()
        dy = self._parallax_target.y() - self._parallax.y()
        if abs(dx) < 0.05 and abs(dy) < 0.05:
            return
        self._parallax = QPointF(self._parallax.x() + dx * 0.14,
                                 self._parallax.y() + dy * 0.14)
        self._apply_parallax()

    def _apply_parallax(self) -> None:
        p = self._parallax
        # фон смещается слабее, стекло — сильнее: получаем глубину
        self.backdrop.set_offset(p.x() * 0.35, p.y() * 0.35)
        for card in self.findChildren(GlassCard):
            card.set_parallax(p.x(), p.y())
        if hasattr(self.sidebar, "set_parallax"):
            self.sidebar.set_parallax(p.x() * 0.75, p.y() * 0.75)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # не пересобираем фон на каждом пикселе — ждём паузу 120 мс
        if self.isVisible():
            self._backdrop_timer.start()

    def changeEvent(self, event) -> None:  # noqa: N802
        # потеря фокуса окна = возможная потеря отпускания мыши на джойстике
        if event.type() == QEvent.WindowDeactivate:
            self.worker.stop_joystick()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.worker.stop_joystick()
        try:
            self.unreal_page.stop_bridge()
        except Exception:
            pass
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._rebuild_backdrop()
        self._parallax_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        # окно скрыто — не жжём CPU на параллакс
        self._parallax_timer.stop()
        super().hideEvent(event)

    # ---------------- навигация ----------------
    def _go(self, index: int) -> None:
        self.stack.fade_to(index)
        for i, item in enumerate(self.nav_items):
            item.setChecked(i == index)
        self.header_title.setText(TITLES[index])

    # ---------------- данные ----------------
    def _on_state(self, state) -> None:
        self.control_page.update_state(state)
        self.log_page.on_state(state)
        self.header_chip.setText(f"PAN {state.pan:+.1f}°   TILT {state.tilt:+.1f}°   "
                                 f"ROLL {state.roll:+.1f}°   {FOLLOW_MODES_RU.get(state.mode, '—')}")

    def _on_connection(self, connected: bool, name: str) -> None:
        self.device_page.set_connected(connected, name)
        color = "#37D08B" if connected else self.theme.appearance.p.muted
        self.conn_label.setText(f"●  {name}" if connected else "●  Нет соединения")
        self.conn_label.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.log_page.append("Подключено" if connected else "Отключено")

    def _on_error(self, message: str) -> None:
        self.log_page.append(f"Ошибка: {message}")

    # ---------------- тема ----------------
    def _on_theme_changed(self) -> None:
        appearance = self.theme.appearance
        self.setStyleSheet(self.theme.stylesheet())
        self.backdrop.set_appearance(appearance)
        self.stack.appearance = appearance
        for item in self.nav_items:
            item.appearance = appearance
            item.update()
        self.caption.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.conn_label.setStyleSheet(
            f"color: {appearance.p.muted}; font-size: 11px;")
        self.device_page.apply_theme()
        self.control_page.apply_theme()
        self.settings_page.apply_theme()
        self.settings_page.sync_from_theme()
        self.log_page.apply_theme()
        self.unreal_page.apply_theme()
        self.sidebar.set_appearance(appearance)
        self._apply_parallax()
        self._rebuild_backdrop()
        self.update()

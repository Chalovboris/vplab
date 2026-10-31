# -*- coding: utf-8 -*-
"""Точка входа приложения Feiyu GIMBAL для Windows 11."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from .core.gimbal import GimbalWorker
from .ui.main_window import MainWindow
from .ui.theme import ThemeManager


def icon_path() -> Path | None:
    """Иконка приложения: работает и из исходников, и из собранного exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    for candidate in (base / "assets" / "icon.ico", base / "assets" / "icon.png"):
        if candidate.exists():
            return candidate
    return None


def _apply_palette(app: QApplication, theme: ThemeManager) -> None:
    appearance = theme.appearance
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(appearance.p.background))
    palette.setColor(QPalette.WindowText, QColor(appearance.p.text))
    palette.setColor(QPalette.Base, QColor(0, 0, 0, 0))
    palette.setColor(QPalette.Text, QColor(appearance.p.text))
    palette.setColor(QPalette.Button, QColor(0, 0, 0, 0))
    palette.setColor(QPalette.ButtonText, QColor(appearance.p.text))
    palette.setColor(QPalette.Highlight, QColor(appearance.accent_color))
    palette.setColor(QPalette.HighlightedText, QColor("#05121A"))
    palette.setColor(QPalette.ToolTipBase, QColor(appearance.p.glass_tint))
    palette.setColor(QPalette.ToolTipText, QColor(appearance.p.text))
    app.setPalette(palette)


def create_app(argv: list[str] | None = None):
    app = QApplication(argv or sys.argv)
    app.setApplicationName("Feiyu GIMBAL")
    app.setOrganizationName("SCORP-Mini2")
    app.setStyle("Fusion")
    icon = icon_path()
    if icon is not None:
        app.setWindowIcon(QIcon(str(icon)))

    theme = ThemeManager()
    _apply_palette(app, theme)
    app.setStyleSheet(theme.stylesheet())

    worker = GimbalWorker()
    window = MainWindow(worker, theme)
    theme.changed.connect(lambda: _apply_palette(app, theme))
    return app, window, worker


def main() -> int:
    app, window, _worker = create_app()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

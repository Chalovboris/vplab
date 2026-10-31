# -*- coding: utf-8 -*-
"""Страницы приложения: устройство, управление, настройки, журнал."""
from __future__ import annotations

import csv
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QCheckBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


def scrollable(content: QWidget) -> QScrollArea:
    """Прозрачная прокрутка — чтобы карточки не сжимались на маленьком окне."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setAttribute(Qt.WA_TranslucentBackground, True)
    area.viewport().setAutoFillBackground(False)
    area.setWidget(content)
    return area

from ..core.protocol import (
    FOLLOW_MODES_RU,
    KEY_FUNCTION_NAMES,
    USER_PARAM_COURSE_FOLLOW_SPEED,
    USER_PARAM_COURSE_STRENGTH,
    USER_PARAM_HORIZONTAL_FINE_TUNING,
    USER_PARAM_JOY_COURSE_SPEED,
    USER_PARAM_JOY_PITCH_SPEED,
    USER_PARAM_PITCH_FOLLOW_SPEED,
    USER_PARAM_PITCH_STRENGTH,
    USER_PARAM_ROLL_STRENGTH,
)
from .glass import AnimatedSwitch, GlassCard, SegmentedControl
from .theme import ACCENTS, PALETTES, ThemeManager
from .widgets import AttitudeGauge, JoystickPad, SliderRow


def page_header(title: str, subtitle: str) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 4)
    layout.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    s = QLabel(subtitle)
    s.setObjectName("PageSubtitle")
    layout.addWidget(t)
    layout.addWidget(s)
    return box


class AccentPicker(QWidget):
    """Ряд цветовых «таблеток» акцента."""

    picked = Signal(str)

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.buttons: dict[str, QPushButton] = {}
        for key, (color, title) in ACCENTS.items():
            btn = QPushButton()
            btn.setToolTip(title)
            btn.setFixedSize(28, 28)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: {color}; border-radius: 14px; border: 2px solid transparent; }}"
                f"QPushButton:hover {{ border-color: rgba(255,255,255,0.6); }}"
            )
            btn.clicked.connect(lambda _=False, k=key: self.theme.update(accent=k))
            layout.addWidget(btn)
            self.buttons[key] = btn
        layout.addStretch(1)

    def refresh(self) -> None:
        for key, btn in self.buttons.items():
            active = key == self.theme.appearance.accent
            btn.setStyleSheet(
                f"QPushButton {{ background: {ACCENTS[key][0]}; border-radius: 14px; "
                f"border: 2px solid {'#FFFFFF' if active else 'transparent'}; }}"
                f"QPushButton:hover {{ border-color: rgba(255,255,255,0.6); }}"
            )


class DevicePage(QWidget):
    def __init__(self, worker, theme: ThemeManager) -> None:
        super().__init__()
        self.worker = worker
        self.theme = theme
        appearance = theme.appearance
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        root.addWidget(page_header("Устройство", "Поиск и подключение стабилизатора по Bluetooth"))

        self.scan_card = GlassCard("Поиск устройств", appearance)
        row = QHBoxLayout()
        self.scan_btn = QPushButton("Сканировать")
        self.scan_btn.setObjectName("Primary")
        self.connect_btn = QPushButton("Подключиться")
        self.connect_btn.setEnabled(False)
        self.disconnect_btn = QPushButton("Отключиться")
        row.addWidget(self.scan_btn)
        row.addWidget(self.connect_btn)
        row.addWidget(self.disconnect_btn)
        row.addStretch(1)
        self.scan_card.layout.addLayout(row)
        self.list = QListWidget()
        self.list.setMinimumHeight(170)
        self.list.itemSelectionChanged.connect(self._on_select)
        self.scan_card.add(self.list)
        self.status = QLabel("Не подключено")
        self.status.setObjectName("Chip")
        self.scan_card.add(self.status)
        root.addWidget(self.scan_card)

        self.info_card = GlassCard("Сведения", appearance)
        grid = QGridLayout()
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(9)
        for i, (key, value) in enumerate((("Модель", "SCORP-Mini 2"),
                                          ("Протокол", "AK (protocolType 2)"),
                                          ("Имя BLE", "FY_SCORP_Mini2_E1"),
                                          ("Телеметрия", "10 Гц · 0.01°"))):
            k = QLabel(key)
            k.setStyleSheet(f"color: {appearance.p.muted}")
            grid.addWidget(k, i, 0)
            grid.addWidget(QLabel(value), i, 1)
        self.info_card.layout.addLayout(grid)
        root.addWidget(self.info_card)
        root.addStretch(1)

        self.scan_btn.clicked.connect(lambda: self.worker.scan())
        self.connect_btn.clicked.connect(self._connect)
        self.disconnect_btn.clicked.connect(self.worker.disconnect)

    def _connect(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.worker.connect(item.data(Qt.UserRole))

    def _on_select(self) -> None:
        self.connect_btn.setEnabled(self.list.currentItem() is not None)

    def set_devices(self, devices: list[dict]) -> None:
        self.list.clear()
        for dev in devices:
            item = QListWidgetItem(f"{dev['name']}   ·   RSSI {dev['rssi']}")
            item.setData(Qt.UserRole, dev["address"])
            self.list.addItem(item)
        if not devices:
            self.list.addItem("Устройства не найдены — включите Bluetooth и отключите телефон")

    def set_connected(self, connected: bool, name: str) -> None:
        self.status.setText(f"Подключено: {name}" if connected else "Не подключено")
        color = "#37D08B" if connected else self.theme.appearance.p.muted
        self.status.setStyleSheet(f"color: {color};")

    def apply_theme(self) -> None:
        appearance = self.theme.appearance
        for card in (self.scan_card, self.info_card):
            card.set_appearance(appearance)


class ControlPage(QWidget):
    def __init__(self, worker, theme: ThemeManager) -> None:
        super().__init__()
        self.worker = worker
        self.theme = theme
        appearance = theme.appearance
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        root.addWidget(page_header("Управление", "Положение камеры, джойстик и режимы следования"))

        top = QHBoxLayout()
        top.setSpacing(14)
        self.position_card = GlassCard("Положение", appearance)
        self.gauge = AttitudeGauge(appearance)
        self.position_card.add(self.gauge)
        chips = QHBoxLayout()
        self.mode_label = QLabel("Режим: —")
        self.mode_label.setObjectName("Chip")
        self.task_label = QLabel("Задача: —")
        self.task_label.setObjectName("Chip")
        self.strength_label = QLabel("Моторы: —")
        self.strength_label.setObjectName("Chip")
        self.raw_label = QLabel("PAN raw: —")
        self.raw_label.setObjectName("Chip")
        self.raw_label.setToolTip("Сырой угол из кадра (−180…+180). Основной показатель — непрерывный pan.")
        for chip in (self.mode_label, self.task_label, self.strength_label, self.raw_label):
            chips.addWidget(chip)
        chips.addStretch(1)
        self.position_card.layout.addLayout(chips)
        top.addWidget(self.position_card, 3)

        self.joystick_card = GlassCard("Джойстик", appearance)
        self.joystick_card.setMinimumWidth(430)
        holder = QHBoxLayout()
        self.pad = JoystickPad(appearance)
        holder.addStretch(1)
        holder.addWidget(self.pad)
        holder.addStretch(1)
        self.joystick_card.layout.addLayout(holder)
        self.speed = SliderRow("Скорость", 1, 7, 4, " °/с", appearance, label_width=84)
        self.joystick_card.add(self.speed)
        hint = QLabel("Тяните джойстик — камера едет, отпустите — останавливается.\n"
                      "Предел железа ≈ 7 °/с, максимум 45° за одно движение.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.hint = hint
        self.joystick_card.add(hint)
        top.addWidget(self.joystick_card, 2)
        root.addLayout(top)

        self.modes_card = GlassCard("Режимы следования", appearance)
        grid = QHBoxLayout()
        grid.setSpacing(10)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        for key, label in (("LOCK", "Блокировка"), ("PF", "Панорама"), ("PTF", "Панорама+наклон"),
                           ("FPV", "FPV"), ("FFW", "Плавно")):
            btn = QPushButton(label)
            btn.setObjectName("Mode")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, k=key: self.worker.set_mode(k))
            grid.addWidget(btn)
            self.mode_group.addButton(btn)
            self.mode_buttons[key] = btn
        self.modes_card.layout.addLayout(grid)
        root.addWidget(self.modes_card)

        self.actions_card = GlassCard("Действия", appearance)
        row = QHBoxLayout()
        center_btn = QPushButton("Центрировать")
        stop_btn = QPushButton("Стоп")
        stop_btn.setObjectName("Danger")
        row.addWidget(center_btn)
        row.addWidget(stop_btn)
        row.addStretch(1)
        ai_box = QVBoxLayout()
        ai_row = QHBoxLayout()
        ai_label = QLabel("Питание AI-модуля")
        ai_label.setStyleSheet("font-size: 12px;")
        self.ai_switch = AnimatedSwitch(appearance)
        self.ai_switch.toggled.connect(self.worker.set_ai_power)
        ai_row.addWidget(ai_label)
        ai_row.addWidget(self.ai_switch)
        ai_row.addStretch(1)
        ai_box.addLayout(ai_row)
        self.gesture_label = QLabel("Трекинг: жест «OK» на гимбале")
        self.gesture_label.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        ai_box.addWidget(self.gesture_label)
        row.addLayout(ai_box)
        self.actions_card.layout.addLayout(row)
        self.box_label = QLabel("Цель: не обнаружена")
        self.box_label.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.actions_card.add(self.box_label)

        # диагностика: что именно сейчас уходит в гимбал
        self.joy_label = QLabel("Джойстик: 0 · 0 (стоп)")
        self.joy_label.setObjectName("Chip")
        self.actions_card.add(self.joy_label)
        root.addWidget(self.actions_card)
        root.addStretch(1)

        center_btn.clicked.connect(lambda: self.worker.center(self.speed.slider.value()))
        stop_btn.clicked.connect(self.worker.stop)
        self.pad.moved.connect(lambda c, p: self.worker.send_joystick(int(c), int(p)))
        self.pad.released.connect(lambda: self.worker.send_joystick(0, 0))
        self.worker.joystickState.connect(self._on_joystick)

    def _on_joystick(self, course: int, pitch: int) -> None:
        if not course and not pitch:
            self.joy_label.setText("Джойстик: 0 · 0 (стоп)")
            self.joy_label.setStyleSheet(f"color: {self.theme.appearance.p.muted};")
        else:
            self.joy_label.setText(f"Джойстик: pan {course:+d} · tilt {pitch:+d}")
            self.joy_label.setStyleSheet(f"color: {self.theme.appearance.accent_color};")

    def update_state(self, state) -> None:
        self.gauge.set_angles(state.pan, state.tilt, state.roll)
        self.mode_label.setText(f"Режим: {FOLLOW_MODES_RU.get(state.mode, '—')}")
        self.task_label.setText(f"Задача: {state.task}")
        self.strength_label.setText("Моторы: " + "/".join(str(v) for v in state.strengths))
        self.raw_label.setText(f"PAN raw: {getattr(state, 'pan_raw', state.pan):+.1f}°")
        if state.tracking_active != self.ai_switch.isChecked():
            self.ai_switch.setChecked(state.tracking_active)
        if state.tracking_locked:
            self.gesture_label.setText("Трекинг: модуль ведёт цель (жест «OK» — стоп)")
            self.gesture_label.setStyleSheet("color: #37D08B; font-size: 11px;")
        elif state.tracking_active:
            self.gesture_label.setText("Трекинг: модуль готов, покажите жест «OK»")
            self.gesture_label.setStyleSheet(f"color: {self.theme.appearance.accent_color}; font-size: 11px;")
        else:
            self.gesture_label.setText("Трекинг: жест «OK» на гимбале")
            self.gesture_label.setStyleSheet(f"color: {self.theme.appearance.p.muted}; font-size: 11px;")
        if state.target_box:
            _, _, sx, sy, ex, ey = state.target_box
            self.box_label.setText(f"Цель: ({sx}, {sy}) – ({ex}, {ey})")
        else:
            self.box_label.setText("Цель: не обнаружена")

    def apply_theme(self) -> None:
        appearance = self.theme.appearance
        for card in (self.position_card, self.joystick_card, self.modes_card, self.actions_card):
            card.set_appearance(appearance)
        self.gauge.set_appearance(appearance)
        self.pad.set_appearance(appearance)
        self.ai_switch.appearance = appearance
        self.ai_switch.update()
        self.hint.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.box_label.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        if hasattr(self, "joy_label"):
            self.joy_label.setStyleSheet(f"color: {appearance.p.muted};")


class SettingsPage(QWidget):
    def __init__(self, worker, theme: ThemeManager) -> None:
        super().__init__()
        self.worker = worker
        self.theme = theme
        appearance = theme.appearance
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        root.addWidget(page_header("Настройки", "Внешний вид, моторы, джойстик, следование и калибровки"))

        body = QWidget()
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 6, 0)
        self.body_layout.setSpacing(14)
        root.addWidget(scrollable(body), 1)

        # ---------- внешний вид ----------
        self.look_card = GlassCard("Внешний вид", appearance)
        theme_row = QHBoxLayout()
        theme_label = QLabel("Тема")
        theme_label.setMinimumWidth(200)
        self.theme_segment = SegmentedControl(
            [(key, palette.title) for key, palette in PALETTES.items()],
            appearance, current=appearance.palette)
        self.theme_segment.changed.connect(lambda key: self.theme.update(palette=key))
        theme_row.addWidget(theme_label)
        theme_row.addWidget(self.theme_segment, 1)
        self.look_card.layout.addLayout(theme_row)

        accent_row = QHBoxLayout()
        accent_label = QLabel("Акцент")
        accent_label.setMinimumWidth(200)
        self.accent_picker = AccentPicker(self.theme)
        accent_row.addWidget(accent_label)
        accent_row.addWidget(self.accent_picker, 1)
        self.look_card.layout.addLayout(accent_row)

        self.transparency = SliderRow("Прозрачность стекла", 10, 90,
                                      int(appearance.glass_alpha * 100), " %", appearance)
        self.transparency.valueChanged.connect(
            lambda v: self.theme.update(glass_alpha=v / 100.0))
        self.look_card.add(self.transparency)

        self.blur_row = SliderRow("Размытие фона", 0, 60, int(appearance.blur), " px", appearance)
        self.blur_row.valueChanged.connect(lambda v: self.theme.update(blur=float(v)))
        self.look_card.add(self.blur_row)

        self.tint_row = SliderRow("Тонировка акцентом", 0, 100,
                                  int(appearance.tint_strength * 100), " %", appearance)
        self.tint_row.valueChanged.connect(
            lambda v: self.theme.update(tint_strength=v / 100.0))
        self.look_card.add(self.tint_row)

        anim_row = QHBoxLayout()
        anim_label = QLabel("Анимации интерфейса")
        anim_label.setMinimumWidth(200)
        self.anim_switch = AnimatedSwitch(appearance, checked=appearance.animations)
        self.anim_switch.toggled.connect(lambda v: self.theme.update(animations=v))
        anim_row.addWidget(anim_label)
        anim_row.addWidget(self.anim_switch)
        anim_row.addStretch(1)
        self.look_card.layout.addLayout(anim_row)

        reset_row = QHBoxLayout()
        reset_btn = QPushButton("Сбросить оформление")
        reset_btn.clicked.connect(self._reset_appearance)
        reset_row.addWidget(reset_btn)
        reset_row.addStretch(1)
        self.look_card.layout.addLayout(reset_row)
        self.body_layout.addWidget(self.look_card)

        # ---------- моторы ----------
        self.motors_card = GlassCard("Сила моторов (0–19)", appearance)
        self.pitch_strength = SliderRow("Наклон (pitch)", 0, 19, 10, "", appearance)
        self.roll_strength = SliderRow("Крен (roll)", 0, 19, 10, "", appearance)
        self.course_strength = SliderRow("Панорама", 0, 19, 10, "", appearance)
        for row_widget in (self.pitch_strength, self.roll_strength, self.course_strength):
            self.motors_card.add(row_widget)
        self.body_layout.addWidget(self.motors_card)

        self.joystick_card = GlassCard("Джойстик", appearance)
        self.joy_pitch = SliderRow("Скорость по наклону", 0, 19, 10, "", appearance)
        self.joy_course = SliderRow("Скорость по панораме", 0, 19, 10, "", appearance)
        self.joystick_card.add(self.joy_pitch)
        self.joystick_card.add(self.joy_course)
        self.body_layout.addWidget(self.joystick_card)

        self.follow_card = GlassCard("Следование", appearance)
        self.follow_pitch = SliderRow("Скорость наклона", 0, 19, 10, "", appearance)
        self.follow_course = SliderRow("Скорость панорамы", 0, 19, 10, "", appearance)
        self.follow_card.add(self.follow_pitch)
        self.follow_card.add(self.follow_course)
        self.body_layout.addWidget(self.follow_card)

        self.calib_card = GlassCard("Калибровка", appearance)
        row = QHBoxLayout()
        gyro_btn = QPushButton("Калибровка гироскопа")
        horiz_btn = QPushButton("Горизонтальная калибровка")
        row.addWidget(gyro_btn)
        row.addWidget(horiz_btn)
        row.addStretch(1)
        self.calib_card.layout.addLayout(row)
        note = QLabel("Стабилизатор должен стоять неподвижно на ровной поверхности.")
        note.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.calib_card.add(note)
        self.body_layout.addWidget(self.calib_card)

        # ---------- горизонталь: поправка (UserParamId.HORIZONTAL_FINE_TUNING = 22) ----------
        self.level_card = GlassCard("Поправка горизонтали", appearance)
        self.level_slider = SliderRow("Поправка", -200, 200, 0, " · 0.1°", appearance)
        self.level_card.add(self.level_slider)
        level_row = QHBoxLayout()
        self.level_read_btn = QPushButton("Прочитать")
        self.level_save_btn = QPushButton("Сохранить")
        self.level_save_btn.setObjectName("Primary")
        self.level_zero_btn = QPushButton("В ноль")
        level_row.addWidget(self.level_read_btn)
        level_row.addWidget(self.level_save_btn)
        level_row.addWidget(self.level_zero_btn)
        level_row.addStretch(1)
        self.level_card.layout.addLayout(level_row)
        self.level_label = QLabel("Поправка в гимбале: —")
        self.level_label.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.level_card.add(self.level_label)
        self.level_allow = QCheckBox("Разрешить запись поправки (может увести моторы в защиту)")
        self.level_allow.toggled.connect(self._update_level_buttons)
        self.level_card.add(self.level_allow)
        level_hint = QLabel("Так делает оригинальное приложение: уровень выставляется вручную, "
                            "а смещение сохраняется параметром 22. Запись по умолчанию заблокирована: "
                            "неверное значение заставляет моторы бороться и уходить в защиту.")
        level_hint.setWordWrap(True)
        level_hint.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.level_card.add(level_hint)
        self.body_layout.addWidget(self.level_card)
        self._update_level_buttons(False)

        self.ai_card = GlassCard("AI-модуль", appearance)
        self.ai_hint = QLabel("Питание модуля (0xA4, адресат 9): включение — серией кадров, выключение — одиночным.\n"
                              "Трекинг по жестам — отдельная функция модуля: жест «OK» запускает и останавливает его "
                              "на самом гимбале. Приложение показывает состояние (task 6 — готов, 7 — ведёт цель) "
                              "и координаты бокса цели из кадра 0xA1.")
        self.ai_hint.setWordWrap(True)
        self.ai_hint.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")
        self.ai_card.add(self.ai_hint)
        self.body_layout.addWidget(self.ai_card)
        self.body_layout.addStretch(1)

        gyro_btn.clicked.connect(lambda: self.worker.calibrate("gyro"))
        horiz_btn.clicked.connect(lambda: self.worker.calibrate("horizontal"))
        self.level_read_btn.clicked.connect(
            lambda: self.worker.read_user_param(USER_PARAM_HORIZONTAL_FINE_TUNING))
        self.level_save_btn.clicked.connect(self._on_level_save)
        self.level_zero_btn.clicked.connect(self._level_zero)
        self.worker.userParamRead.connect(self._on_user_param)
        for slider, param in (
            (self.pitch_strength, USER_PARAM_PITCH_STRENGTH),
            (self.roll_strength, USER_PARAM_ROLL_STRENGTH),
            (self.course_strength, USER_PARAM_COURSE_STRENGTH),
            (self.joy_pitch, USER_PARAM_JOY_PITCH_SPEED),
            (self.joy_course, USER_PARAM_JOY_COURSE_SPEED),
            (self.follow_pitch, USER_PARAM_PITCH_FOLLOW_SPEED),
            (self.follow_course, USER_PARAM_COURSE_FOLLOW_SPEED),
        ):
            slider.valueChanged.connect(lambda v, p=param: self.worker.set_user_param(p, v))

    def _reset_appearance(self) -> None:
        self.theme.update(palette="graphite", accent="azure", glass_alpha=0.42,
                          blur=34.0, tint_strength=0.40, animations=True)
        self.theme_segment.select("graphite")
        self.accent_picker.refresh()

    def _level_zero(self) -> None:
        if not self.level_allow.isChecked():
            return
        self.level_slider.set_value(0)
        self.worker.set_user_param(USER_PARAM_HORIZONTAL_FINE_TUNING, 0)

    def _update_level_buttons(self, enabled: bool) -> None:
        self.level_save_btn.setEnabled(enabled)
        self.level_zero_btn.setEnabled(enabled)

    def _on_level_save(self) -> None:
        if not self.level_allow.isChecked():
            return
        value = max(-100, min(100, self.level_slider.slider.value()))
        self.worker.set_user_param(USER_PARAM_HORIZONTAL_FINE_TUNING, value)
        self.level_label.setText(f"Записано: {value / 10.0:+.1f}° ({value})")

    def _on_user_param(self, param_id: int, value: int) -> None:
        if param_id != USER_PARAM_HORIZONTAL_FINE_TUNING:
            return
        self.level_slider.set_value(value)
        self.level_label.setText(f"Поправка в гимбале: {value / 10.0:+.1f}° ({value})")

    def sync_from_theme(self) -> None:
        a = self.theme.appearance
        self.theme_segment.blockSignals(True)
        self.theme_segment.select(a.palette)
        self.theme_segment.blockSignals(False)
        self.accent_picker.refresh()
        self.transparency.set_value(int(a.glass_alpha * 100))
        self.blur_row.set_value(int(a.blur))
        self.tint_row.set_value(int(a.tint_strength * 100))
        self.anim_switch.setChecked(a.animations, animate=False)

    def apply_theme(self) -> None:
        appearance = self.theme.appearance
        for card in (self.look_card, self.motors_card, self.joystick_card,
                     self.follow_card, self.calib_card, self.level_card, self.ai_card):
            card.set_appearance(appearance)
        self.theme_segment.appearance = appearance
        self.theme_segment.update()
        self.accent_picker.refresh()
        self.anim_switch.appearance = appearance
        self.anim_switch.update()
        self.ai_hint.setStyleSheet(f"color: {appearance.p.muted}; font-size: 11px;")


class LogPage(QWidget):
    def __init__(self, worker, theme: ThemeManager) -> None:
        super().__init__()
        self.worker = worker
        self.theme = theme
        appearance = theme.appearance
        self.recording = False
        self.record_path: Path | None = None
        self.record_file = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        root.addWidget(page_header("Журнал", "События соединения, жесты и запись траектории в CSV"))

        self.card = GlassCard("События", appearance)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMinimumHeight(250)
        self.card.add(self.text)
        row = QHBoxLayout()
        clear_btn = QPushButton("Очистить")
        self.record_btn = QPushButton("Начать запись")
        self.record_btn.setObjectName("Primary")
        row.addWidget(clear_btn)
        row.addWidget(self.record_btn)
        row.addStretch(1)
        self.card.layout.addLayout(row)
        root.addWidget(self.card)
        root.addStretch(1)

        clear_btn.clicked.connect(self.text.clear)
        self.record_btn.clicked.connect(self._toggle_record)

    def _toggle_record(self) -> None:
        if self.recording:
            self.recording = False
            self.record_btn.setText("Начать запись")
            if self.record_file:
                self.record_file.close()
                self.record_file = None
            self.append(f"Запись остановлена: {self.record_path}")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить траекторию", "trajectory.csv",
                                              "CSV (*.csv)")
        if not path:
            return
        self.record_path = Path(path)
        self.record_file = open(self.record_path, "w", newline="", encoding="utf-8")
        csv.writer(self.record_file, delimiter=";").writerow(["t", "pan", "tilt", "roll", "mode", "task"])
        self.recording = True
        self.record_btn.setText("Остановить запись")
        self.append(f"Запись в {self.record_path}")

    def append(self, message: str) -> None:
        self.text.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {message}")

    def on_state(self, state) -> None:
        if self.recording and self.record_file:
            csv.writer(self.record_file, delimiter=";").writerow(
                [f"{time.time():.3f}", f"{state.pan:.2f}", f"{state.tilt:.2f}",
                 f"{state.roll:.2f}", state.mode, state.task])
        if state.last_key_event is not None:
            name = KEY_FUNCTION_NAMES.get(state.last_key_event)
            if name:
                self.append(f"Жест/клавиша: {name} (тип {state.last_key_event})")
        # диагностика «прыжков» pan: переход через границу ±180°
        wraps = getattr(state, "pan_wraps", 0)
        if wraps != getattr(self, "_last_wraps", 0):
            self._last_wraps = wraps
            self.append(f"pan: переход через ±180° (raw {state.pan_raw:+.1f}°, "
                        f"непрерывно {state.pan:+.1f}°, всего переходов {wraps})")
        # настоящий скачок (не связанный с переходом границы)
        raw = state.pan_raw
        prev = getattr(self, "_last_pan_raw", None)
        if prev is not None:
            delta = raw - prev
            if delta > 180.0:
                delta -= 360.0
            elif delta < -180.0:
                delta += 360.0
            if abs(delta) > 15.0:
                self.append(f"pan: скачок {prev:+.1f}° → {raw:+.1f}° (Δ {delta:+.1f}°), "
                            f"task={state.task}, mode={state.mode}")
        self._last_pan_raw = raw

    def apply_theme(self) -> None:
        appearance = self.theme.appearance
        self.card.set_appearance(appearance)

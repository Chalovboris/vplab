# -*- coding: utf-8 -*-
"""Протокол FeiyuTech SCORP-Mini 2 (AK, protocolType 2): кадры, CRC, разбор телеметрии.

Формат кадра:
    A5 5A | src | dest | cmd_id1 | cmd_id2 | msg_id | len(LE16) | data[len] | CRC16(LE)
    cmdType = (cmd_id2 & 0xE0) >> 5,  cmdId = cmd_id1 | ((cmd_id2 & 0x1F) << 8)
    CRC-16/XMODEM (poly 0x1021, init 0), little-endian, по байтам src…data.
"""
from __future__ import annotations

import struct
import time
from dataclasses import dataclass, field

# --- команды (проверены на устройстве) ---
CMD_JOYSTICK = 0x0E
CMD_STATE = 0x1E
CMD_SYS_PARAMS = 0x1F
CMD_USER_PARAMS = 0x20
CMD_FOLLOW_MODE = 0x32
CMD_USE_MODE = 0x33
CMD_GYRO_CALIBRATION = 0x28
CMD_AUTO_TUNE = 0x82
CMD_AI_POWER = 0xA4
# 0xA1 — бокс цели от AI-модуля (type, typeValue, startX, startY, endX, endY)
CMD_TRACKING_BOX = 0xA1
# 0x50 — события клавиш/жестов (KeyFunction): 10 SMART_FOLLOW, 17 SMART_FACE_FOLLOWING, 11 LOCK_IN_CENTER
CMD_KEY_EVENT = 0x50
CMD_WARNING_PUSH = 0x77          # GIMBAL_WARNING_PUSH
CMD_PROTECTION_SHUTDOWN = 0x62   # GIMBAL_PROTECTION_SHUTDOWN_PUSH
CMD_GIMBAL_RESET = 0x61          # GIMBAL_RESET_PUSH
CMD_ANGLE_LIMIT = 0x65           # GIMBAL_ANGLE_LIMIT_PUSH

KEY_FUNCTION_NAMES = {
    10: "Умное слежение (жест)",
    17: "Слежение за лицом (жест)",
    11: "Фиксация по центру",
    7: "Джойстик",
    5: "Изменение параметра",
    6: "Меню",
    0: "Фото",
    1: "Видео",
    2: "Режим камеры",
    3: "Смена камеры",
}

# коды защиты из assets/config/gimbal-core-common.json → autoShutdownReason
SHUTDOWN_REASONS = {
    0: "низкое питание",
    1: "перегрев",
    2: "нет нагрузки (пустой ход)",
    3: "перегрузка",
    4: "тряска/вибрация",
    5: "внутренняя ошибка",
    6: "внутренняя ошибка",
    7: "внутренняя ошибка",
    8: "ось tilt не разблокирована",
    9: "ось roll не разблокирована",
    10: "ось pan не разблокирована",
}

FOLLOW_MODES = {"LOCK": 0, "PF": 1, "PTF": 2, "FPV": 3, "FFW": 4}
FOLLOW_MODES_RU = {
    0: "Блокировка",
    1: "Слежение за панорамой",
    2: "Панорама + наклон",
    3: "FPV (все оси)",
    4: "Плавное следование",
}
USER_PARAM_AI_POWER = 34
USER_PARAM_HORIZONTAL_FINE_TUNING = 22   # поправка горизонтали, 0.1°
USER_PARAM_PITCH_STRENGTH = 7
USER_PARAM_ROLL_STRENGTH = 8
USER_PARAM_COURSE_STRENGTH = 9
USER_PARAM_JOY_PITCH_SPEED = 12
USER_PARAM_JOY_COURSE_SPEED = 13
USER_PARAM_PITCH_FOLLOW_SPEED = 15
USER_PARAM_COURSE_FOLLOW_SPEED = 19


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def build_frame(dest: int, cmd_type: int, cmd_id: int, data: bytes = b"", msg_id: int = 0) -> bytes:
    body = bytes([3, dest]) + struct.pack("<H", (cmd_type << 13) | cmd_id) + bytes([msg_id]) + \
           struct.pack("<H", len(data)) + data
    return b"\xa5\x5a" + body + struct.pack("<H", crc16_xmodem(body))


def joystick_frame(course: int, pitch: int, enable_roll: bool = False) -> bytes:
    data = bytes([1 if enable_roll else 0]) + struct.pack("<h", int(course)) + struct.pack("<h", int(pitch))
    return build_frame(0, 0, CMD_JOYSTICK, data)


def follow_mode_frame(mode_value: int) -> bytes:
    return build_frame(2, 1, CMD_FOLLOW_MODE, bytes([mode_value & 0xFF]))


def ai_power_frame(on: bool) -> bytes:
    return build_frame(10 if on else 9, 1, CMD_AI_POWER, bytes([1 if on else 0]))


def user_param_frame(param_id: int, value: int) -> bytes:
    """USER_PARAMS (0x20): [paramId, int16 LE value] — как отдаёт GET и как пишет приложение."""
    data = bytes([param_id & 0xFF]) + struct.pack("<h", int(value))
    return build_frame(2, 1, CMD_USER_PARAMS, data)


def s16le(lo: int, hi: int) -> int:
    value = lo | (hi << 8)
    return value - 0x10000 if value & 0x8000 else value


@dataclass
class GimbalState:
    pan: float = 0.0
    tilt: float = 0.0
    roll: float = 0.0
    mode: int = -1
    task: int = -1
    strengths: tuple[int, int, int] = (-1, -1, -1)
    peripherals: int = 0
    handle_level: int = -1
    frames: int = 0
    bad_crc: int = 0
    updated_at: float = 0.0
    target_box: tuple | None = None       # (type, typeValue, startX, startY, endX, endY)
    last_key_event: int | None = None     # KeyFunction.type — жест/клавиша
    pan_raw: float = 0.0                  # как пришло из кадра (−180…+180)
    pan_unwrapped: float = 0.0            # непрерывная шкала
    pan_initialized: bool = False
    pan_wraps: int = 0                    # сколько раз угол перешёл границу ±180°
    user_params: dict = field(default_factory=dict)   # paramId → значение
    last_param: tuple | None = None                   # (paramId, value) последнего изменения
    warning: str = ""                                  # последнее предупреждение гимбала
    protection: bool = False                           # сработала защита (0x62)
    warning_count: int = 0

    @property
    def tracking_active(self) -> bool:
        return self.task in (6, 7)

    @property
    def tracking_locked(self) -> bool:
        """Модуль ведёт цель (task=7), а не просто готов (task=6)."""
        return self.task == 7

    @property
    def mode_name(self) -> str:
        return FOLLOW_MODES_RU.get(self.mode, "—")

    @property
    def age(self) -> float:
        return time.time() - self.updated_at if self.updated_at else 999.0


class StreamParser:
    """Собирает кадры из BLE-чанков и обновляет состояние."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.state = GimbalState()
        self.on_state = None  # callback(state)

    def feed(self, chunk: bytes) -> None:
        self.buffer.extend(chunk)
        while True:
            start = self.buffer.find(b"\xa5\x5a")
            if start < 0:
                self.buffer.clear()
                return
            if start:
                del self.buffer[:start]
            if len(self.buffer) < 9:
                return
            length = self.buffer[7] | (self.buffer[8] << 8)
            end = 9 + length
            if len(self.buffer) < end + 2:
                return
            body = bytes(self.buffer[2:end])
            if crc16_xmodem(body) == (self.buffer[end] | (self.buffer[end + 1] << 8)):
                cmd_id = self.buffer[4] | ((self.buffer[5] & 0x1F) << 8)
                payload = bytes(self.buffer[9:end])
                if cmd_id == CMD_STATE and length >= 7:
                    self._parse_state(payload, length)
                elif cmd_id == CMD_USER_PARAMS and length >= 3:
                    # [paramId, int16 value] — ответ на GET или push об изменении
                    param_id = payload[0]
                    if param_id != 0xFF:
                        value = s16le(payload[1], payload[2])
                        self.state.user_params[param_id] = value
                        self.state.last_param = (param_id, value)
                        self.state.updated_at = time.time()
                        if self.on_state:
                            self.on_state(self.state)
                elif cmd_id == CMD_TRACKING_BOX and length >= 10:
                    self._parse_target_box(payload)
                elif cmd_id in (CMD_WARNING_PUSH, CMD_PROTECTION_SHUTDOWN,
                                CMD_GIMBAL_RESET, CMD_ANGLE_LIMIT):
                    labels = {
                        CMD_WARNING_PUSH: "предупреждение",
                        CMD_PROTECTION_SHUTDOWN: "ЗАЩИТА: отключение моторов",
                        CMD_GIMBAL_RESET: "сброс гимбала",
                        CMD_ANGLE_LIMIT: "достигнут предел угла",
                    }
                    detail = ""
                    if cmd_id == CMD_PROTECTION_SHUTDOWN and payload:
                        code = payload[0]
                        detail = f" · код {code}: {SHUTDOWN_REASONS.get(code, 'неизвестно')}"
                    self.state.warning = f"{labels[cmd_id]}{detail} · {payload.hex()}"
                    self.state.warning_count += 1
                    if cmd_id == CMD_PROTECTION_SHUTDOWN:
                        self.state.protection = True
                    self.state.updated_at = time.time()
                    if self.on_state:
                        self.on_state(self.state)
                elif cmd_id == CMD_KEY_EVENT and length >= 1:
                    self.state.last_key_event = payload[0]
                    self.state.updated_at = time.time()
                    if self.on_state:
                        self.on_state(self.state)
                del self.buffer[:end + 2]
            else:
                self.state.bad_crc += 1
                del self.buffer[:1]

    def _parse_state(self, d: bytes, length: int) -> None:
        st = self.state
        st.tilt = s16le(d[1], d[2]) / 100.0
        st.roll = s16le(d[3], d[4]) / 100.0
        raw_pan = s16le(d[5], d[6]) / 100.0
        # pan в протоколе знаковый (−180…+180): на границе значение «прыгает».
        # Разворачиваем в непрерывную шкалу и считаем такие переходы.
        if not st.pan_initialized:
            st.pan = raw_pan
            st.pan_unwrapped = raw_pan
            st.pan_initialized = True
        else:
            delta = raw_pan - st.pan_raw
            if delta > 180.0:
                delta -= 360.0
                st.pan_wraps += 1
            elif delta < -180.0:
                delta += 360.0
                st.pan_wraps += 1
            st.pan_unwrapped += delta
            st.pan = st.pan_unwrapped
        st.pan_raw = raw_pan
        if length > 9:
            st.task = d[9]
        st.mode = d[16] if length > 16 and d[16] != 0xFF else (d[0] & 7)
        if length > 12:
            st.strengths = (d[10], d[11], d[12])
        if length > 15:
            st.peripherals = d[14] | (d[15] << 8)
        if length > 13:
            st.handle_level = d[13]
        st.frames += 1
        st.updated_at = time.time()
        if self.on_state:
            self.on_state(st)

    def _parse_target_box(self, d: bytes) -> None:
        """0xA1: type, typeValue, startX, startY, endX, endY (int16 LE)."""
        st = self.state
        st.target_box = (d[0], d[1],
                         s16le(d[2], d[3]), s16le(d[4], d[5]),
                         s16le(d[6], d[7]), s16le(d[8], d[9]))
        st.updated_at = time.time()
        if self.on_state:
            self.on_state(st)

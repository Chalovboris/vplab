# -*- coding: utf-8 -*-
"""BLE-слой: отдельный поток с asyncio-циклом и сигналы Qt для UI."""
from __future__ import annotations

import asyncio
import threading
import time

from PySide6.QtCore import QObject, Signal
from bleak import BleakClient, BleakScanner

from .protocol import (
    CMD_AI_POWER,
    CMD_FOLLOW_MODE,
    CMD_GYRO_CALIBRATION,
    CMD_USER_PARAMS,
    FOLLOW_MODES,
    GimbalState,
    StreamParser,
    ai_power_frame,
    build_frame,
    follow_mode_frame,
    crc16_xmodem,
    joystick_frame,
    user_param_frame,
)

WRITE_UUID = "0000ff01-0000-1000-8000-00805f9b34fb"
TELEMETRY_UDP = ("127.0.0.1", 55600)
NOTIFY_UUID = "0000ff02-0000-1000-8000-00805f9b34fb"
NAME_FILTER = "FY_SCORP"

TILT_MIN, TILT_MAX = -60.0, 137.0
ROLL_MIN, ROLL_MAX = -40.0, 40.0
MAX_MOVE = 45.0
MAX_SPEED = 7.5          # физический потолок железа, °/с
MIN_SPEED = 1.0
SPEED_GAIN = 34.6        # единиц джойстика на °/с
TOLERANCE = 0.3
JOY_RATE = 30.0
ZERO_FRAMES = 30


class _UdpForwarder:
    """Отдаёт углы в UE через UDP — плагин VPGimbalLink применяет их со сглаживанием."""

    def __init__(self) -> None:
        import socket as _socket
        self.sock = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        self.enabled = False
        self.sent = 0

    def send(self, pan: float, tilt: float, roll: float) -> None:
        if not self.enabled:
            return
        import json as _json
        import time as _time
        try:
            payload = _json.dumps({"pan": pan, "tilt": tilt, "roll": roll,
                                   "t": _time.time()}).encode()
            self.sock.sendto(payload, TELEMETRY_UDP)
            self.sent += 1
        except Exception:
            pass


class GimbalWorker(QObject):
    stateUpdated = Signal(object)          # GimbalState
    connectionChanged = Signal(bool, str)  # connected, device name
    devicesFound = Signal(list)            # [{address, name, rssi}]
    logMessage = Signal(str)
    errorOccurred = Signal(str)
    modeChanged = Signal(int)
    trackingChanged = Signal(bool)
    joystickState = Signal(int, int)      # текущая команда джойстика (course, pitch)
    userParamRead = Signal(int, int)      # paramId, value

    def __init__(self) -> None:
        super().__init__()
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True, name="gimbal-ble")
        self.thread.start()
        self.client: BleakClient | None = None
        self.device: dict | None = None
        self.forwarder = _UdpForwarder()
        self.parser = StreamParser()
        self.parser.on_state = self._on_state
        self._moving = False
        self._joy_values: tuple[int, int] = (0, 0)
        self._joy_task: asyncio.Future | None = None
        self._joy_last_update: float = 0.0
        self._joy_active_logged: bool = False
        self._cache: dict = {}

    # ---------------- инфраструктура ----------------
    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _submit(self, coro, timeout: float = 120.0):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def set_telemetry_forward(self, enabled: bool) -> int:
        """Включает/выключает пересылку углов в UE (UDP 55600). Возвращает счётчик пакетов."""
        self.forwarder.enabled = enabled
        return self.forwarder.sent

    def _on_state(self, state: GimbalState) -> None:
        self.stateUpdated.emit(state)
        try:
            self.forwarder.send(state.pan, state.tilt, state.roll)
        except Exception:
            pass

    def _log(self, text: str) -> None:
        self.logMessage.emit(text)

    # ---------------- BLE ----------------
    async def _scan(self, timeout: float = 8.0) -> list[dict]:
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        out = []
        for address, (device, adv) in found.items():
            name = device.name or adv.local_name or ""
            if NAME_FILTER.lower() in name.lower():
                self._cache[address] = device
                out.append({"address": address, "name": name, "rssi": adv.rssi})
        return sorted(out, key=lambda d: -d["rssi"])

    async def _find_device(self, address: str | None, attempts: int = 4):
        for attempt in range(attempts):
            # сначала свежий поиск: кэш от прошлого скана на Windows может быть «мёртвым»
            if address:
                device = await BleakScanner.find_device_by_address(address, timeout=8.0)
                if device is not None:
                    self._cache[address] = device
                    return device
            device = await BleakScanner.find_device_by_filter(
                lambda d, adv: NAME_FILTER.lower() in (d.name or adv.local_name or "").lower(),
                timeout=10.0,
            )
            if device is not None:
                self._cache[device.address] = device
                return device
            if address and address in self._cache:
                self._log("Использую устройство из кэша сканирования")
                return self._cache[address]
            self._log(f"Поиск устройства: попытка {attempt + 1}/{attempts} не удалась")
            await asyncio.sleep(1.0)
        return None

    async def _connect(self, address: str | None) -> None:
        await self._disconnect()
        device = await self._find_device(address)
        if device is None:
            raise RuntimeError("Стабилизатор не найден. Разбудите его (нажмите кнопку) и убедитесь, "
                              "что телефон отключён от него.")
        self.parser = StreamParser()
        self.parser.on_state = self._on_state
        notify = lambda _s, data: self.parser.feed(bytes(data))  # noqa: E731

        async def open_link() -> BleakClient:
            client = BleakClient(device, timeout=25.0)
            await asyncio.wait_for(client.connect(), timeout=35.0)
            # гимбалу нужно время, чтобы отдать таблицу GATT после переподключения
            await asyncio.sleep(0.6)
            return client

        client = await open_link()
        try:
            await client.start_notify(NOTIFY_UUID, notify)
        except Exception as exc:  # noqa: BLE001
            # характер не найден — почти всегда устаревший кэш GATT: полный реконнект
            self._log(f"GATT не готов ({exc}); переподключаюсь")
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(1.5)
            client = await open_link()
            await client.start_notify(NOTIFY_UUID, notify)

        self.client = client
        self.device = {"address": device.address, "name": device.name}
        await asyncio.sleep(1.0)
        self.connectionChanged.emit(True, device.name or device.address)
        self._log(f"Подключено: {device.name} ({device.address})")

    async def _disconnect(self) -> None:
        self._joy_values = (0, 0)
        self._joy_active_logged = False
        client, self.client = self.client, None
        if client is None:
            return
        try:
            await client.stop_notify(NOTIFY_UUID)
        except Exception:  # noqa: BLE001
            pass
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            pass
        self.connectionChanged.emit(False, "")
        self._log("Соединение закрыто")

    async def _write(self, frame: bytes) -> None:
        if self.client is None:
            raise RuntimeError("Нет соединения со стабилизатором")
        await self.client.write_gatt_char(WRITE_UUID, frame, response=False)

    # ---------------- движение ----------------
    async def _move_axis(self, axis: str, delta: float, speed: float) -> dict:
        if abs(delta) < 1e-6:
            return {"axis": axis, "requested": 0.0, "moved": 0.0}
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        sign = -1.0 if axis == "pan" else 1.0
        joy = int(max(30, min(1024, round(speed * SPEED_GAIN))))
        st = self.parser.state
        before = {"pan": st.pan, "tilt": st.tilt, "roll": st.roll}[axis]
        started = time.monotonic()
        timeout = max(30.0, abs(delta) / speed * 3.0 + 5.0)
        period = 1.0 / JOY_RATE
        last_t, last_pos, v_smooth = 0.0, before, 0.0
        self._moving = True
        try:
            while True:
                if time.monotonic() - started > timeout:
                    break
                current = {"pan": st.pan, "tilt": st.tilt, "roll": st.roll}[axis]
                now = time.monotonic()
                if last_t and now - last_t > 0.02:
                    v_inst = (current - last_pos) / (now - last_t)
                    v_smooth = 0.7 * v_smooth + 0.3 * v_inst
                    last_t, last_pos = now, current
                elif not last_t:
                    last_t, last_pos = now, current
                remaining = delta - ((current + v_smooth * 0.20) - before)
                if abs(remaining) <= 0.4:
                    break
                brake = max(2.5, abs(v_smooth) * 0.5)
                v = speed if abs(remaining) > brake else 1.5
                joy_now = int(max(30, min(1024, round(v * SPEED_GAIN))))
                direction = 1 if remaining > 0 else -1
                course = int(joy_now * sign * direction) if axis == "pan" else 0
                pitch = int(joy_now * direction) if axis == "tilt" else 0
                await self._write(joystick_frame(course, pitch))
                await asyncio.sleep(period)
        finally:
            for _ in range(ZERO_FRAMES):
                try:
                    await self._write(joystick_frame(0, 0))
                except Exception:  # noqa: BLE001
                    break
                await asyncio.sleep(period)
            self._moving = False
        await asyncio.sleep(0.25)
        for _ in range(4):
            current = {"pan": st.pan, "tilt": st.tilt, "roll": st.roll}[axis]
            remaining = delta - (current - before)
            if abs(remaining) <= TOLERANCE:
                break
            direction = 1 if remaining > 0 else -1
            small = int(max(30, round(1.5 * SPEED_GAIN)))
            course = int(small * sign * direction) if axis == "pan" else 0
            pitch = int(small * direction) if axis == "tilt" else 0
            for _ in range(2):
                await self._write(joystick_frame(course, pitch))
                await asyncio.sleep(1.0 / JOY_RATE)
            for _ in range(ZERO_FRAMES):
                await self._write(joystick_frame(0, 0))
                await asyncio.sleep(1.0 / JOY_RATE)
            await asyncio.sleep(0.15)
        after = {"pan": st.pan, "tilt": st.tilt, "roll": st.roll}[axis]
        return {"axis": axis, "requested": delta, "moved": round(after - before, 2)}

    async def _move(self, pan: float, tilt: float, speed: float) -> dict:
        st = self.parser.state
        if st.frames == 0:
            raise RuntimeError("Нет телеметрии: стабилизатор не передаёт состояние")
        if abs(pan) > MAX_MOVE or abs(tilt) > MAX_MOVE:
            raise ValueError(f"Максимум {MAX_MOVE:.0f}° за одно движение")
        if not (TILT_MIN <= st.tilt + tilt <= TILT_MAX):
            raise ValueError(f"Наклон выйдет за пределы {TILT_MIN:.0f}…{TILT_MAX:.0f}°")
        result = []
        if abs(pan) > 1e-6:
            result.append(await self._move_axis("pan", pan, speed))
        if abs(tilt) > 1e-6:
            result.append(await self._move_axis("tilt", tilt, speed))
        return {"moved": result, "state": st}

    # ---------------- публичное API (из UI-потока) ----------------
    def scan(self, timeout: float = 8.0) -> None:
        async def job():
            try:
                devices = await self._scan(timeout)
                self.devicesFound.emit(devices)
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def connect(self, address: str | None = None) -> None:
        async def job():
            try:
                await self._connect(address)
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
                self.connectionChanged.emit(False, "")
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def disconnect(self) -> None:
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._disconnect()))

    def move(self, pan: float, tilt: float, speed: float) -> None:
        async def job():
            try:
                result = await self._move(pan, tilt, speed)
                moved = ", ".join(f"{m['axis']} {m['moved']:+.2f}°" for m in result["moved"])
                self._log(f"Движение: {moved}")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def stop(self) -> None:
        """Аварийный стоп: гасит и фоновый джойстик, и текущее движение."""
        self._joy_values = (0, 0)
        self._joy_last_update = time.monotonic()

        async def job():
            try:
                for _ in range(ZERO_FRAMES):
                    await self._write(joystick_frame(0, 0))
                    await asyncio.sleep(1.0 / JOY_RATE)
                self._log("Стоп: оси отпущены")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def center(self, speed: float = 4.0) -> None:
        async def job():
            try:
                st = self.parser.state
                if abs(st.pan) > TOLERANCE:
                    await self._move_axis("pan", -st.pan, min(speed, MAX_SPEED))
                if abs(st.tilt) > TOLERANCE:
                    await self._move_axis("tilt", -st.tilt, min(speed, MAX_SPEED))
                self._log("Возврат в ноль выполнен")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def set_mode(self, mode: str) -> None:
        async def job():
            try:
                value = FOLLOW_MODES[mode]
                await self._write(follow_mode_frame(value))
                await asyncio.sleep(1.0)
                self.modeChanged.emit(self.parser.state.mode)
                self._log(f"Режим: {mode}")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def set_ai_power(self, on: bool) -> None:
        """Питание AI-модуля (0xA4, dest 9). Включение — серией кадров: одиночный модуль игнорирует.

        Трекинг при этом НЕ включается: его запускает жест «OK» на самом гимбале (device-side).
        """
        async def job():
            try:
                for _ in range(3):
                    if on:
                        for _ in range(12):
                            await self._write(ai_power_frame(True))
                            await asyncio.sleep(0.5)
                        await asyncio.sleep(1.5)
                    else:
                        for _ in range(2):
                            await self._write(ai_power_frame(False))
                            await asyncio.sleep(0.6)
                        await asyncio.sleep(1.0)
                    if self.parser.state.tracking_active == on:
                        break
                powered = self.parser.state.tracking_active
                self.trackingChanged.emit(powered)
                self._log(f"AI-модуль: питание {'вкл' if on else 'выкл'} "
                          f"(task={self.parser.state.task})")
                if on and not powered:
                    self.errorOccurred.emit("AI-модуль не поднялся: проверьте питание гимбала и повторите")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def set_tracking(self, on: bool) -> None:
        """Совместимость: трекинг по BLE не управляется — управляем питанием модуля."""
        self.set_ai_power(on)

    def set_user_param(self, param_id: int, value: int) -> None:
        async def job():
            try:
                await self._write(user_param_frame(param_id, value))
                self._log(f"Параметр {param_id} = {value}")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    def read_user_param(self, param_id: int, timeout: float = 2.5) -> None:
        """Читает пользовательский параметр (GET 0x20) и возвращает его сигналом."""
        async def job():
            try:
                self.parser.state.last_param = None
                await self._write(build_frame(2, 2, 0x20, bytes([param_id & 0xFF])))
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    last = self.parser.state.last_param
                    if last and last[0] == param_id:
                        self.userParamRead.emit(param_id, last[1])
                        self._log(f"Параметр {param_id} прочитан: {last[1]}")
                        return
                    await asyncio.sleep(0.05)
                self.errorOccurred.emit(f"Параметр {param_id}: нет ответа от гимбала")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

    # ---------------- непрерывный джойстик ----------------
    def send_joystick(self, course: int, pitch: int) -> None:
        """Обновляет целевые значения; фоновый цикл шлёт кадры 25 Гц, пока не отпустят."""
        self._joy_values = (int(course), int(pitch))
        self._joy_last_update = time.monotonic()
        self.joystickState.emit(int(course), int(pitch))
        if self._joy_task is None or self._joy_task.done():
            self.loop.call_soon_threadsafe(
                lambda: setattr(self, "_joy_task", asyncio.ensure_future(self._joy_loop())))

    def stop_joystick(self) -> None:
        """Принудительный ноль: используется при деактивации окна и как аварийный сброс."""
        self._joy_values = (0, 0)
        self._joy_last_update = time.monotonic()
        self.joystickState.emit(0, 0)
        if self._joy_task is None or self._joy_task.done():
            self.loop.call_soon_threadsafe(
                lambda: setattr(self, "_joy_task", asyncio.ensure_future(self._joy_loop())))

    async def _joy_loop(self) -> None:
        period = 1.0 / JOY_RATE
        zero_ticks = 0
        while True:
            if self.client is None:
                self._joy_active_logged = False
                return
            course, pitch = getattr(self, "_joy_values", (0, 0))
            # сторож: если UI давно не присылал новых значений (потеряли отпускание мыши,
            # окно потеряло фокус и т.п.) — принудительно тормозим, иначе гимбал едет вечно
            if course or pitch:
                if time.monotonic() - self._joy_last_update > 0.5:
                    course = pitch = 0
                    self._joy_values = (0, 0)
                    self.joystickState.emit(0, 0)
                    if self._joy_active_logged:
                        self.logMessage.emit("Джойстик: авто-стоп (нет обновлений от UI)")
                        self._joy_active_logged = False
                elif not self._joy_active_logged:
                    direction = "pan" if abs(course) >= abs(pitch) else "tilt"
                    sign = "+" if (course if direction == "pan" else pitch) > 0 else "-"
                    self.logMessage.emit(f"Джойстик: {direction} {sign}, величина "
                                         f"{max(abs(course), abs(pitch))}")
                    self._joy_active_logged = True
            try:
                await self._write(joystick_frame(course, pitch))
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
                return
            await asyncio.sleep(period)
            if course == 0 and pitch == 0:
                zero_ticks += 1
                if zero_ticks >= ZERO_FRAMES:
                    self._joy_active_logged = False
                    return
            else:
                zero_ticks = 0

    def calibrate(self, kind: str) -> None:
        async def job():
            try:
                data = b"\x01" if kind == "gyro" else b"\x02"
                await self._write(build_frame(2, 1, CMD_GYRO_CALIBRATION, data))
                self._log(f"Калибровка: {kind}")
            except Exception as exc:  # noqa: BLE001
                self.errorOccurred.emit(str(exc))
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(job()))

# -*- coding: utf-8 -*-
"""Страница «Unreal»: связь с MCP/UE, настройки трансляции телеметрии, монитор.

Возможности:
  • проверка моста редактора (TCP 55557) и Remote Control API (HTTP 30010);
  • запуск/остановка моста штатив → камера UE прямо из приложения;
  • параметры трансляции: частота, FOV, предсказание, режим (абсолют/ноль);
  • живой монитор: углы, задержка p50/p95, частота, дрожание, ошибки.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QProcess
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .glass import GlassCard
from .pages import scrollable

def _default_bridge_path() -> str:
    """Путь к мосту: VPLAB_BRIDGE → старый путь автора → ~/VPLab/gimbal_ue_bridge.py."""
    env = os.environ.get("VPLAB_BRIDGE")
    if env:
        return env
    legacy = r"G:\Проект_доработки_штатива\UE_LiveLink\mcp\gimbal_ue_bridge.py"
    if os.path.exists(legacy):
        return legacy
    return str(Path.home() / "VPLab" / "gimbal_ue_bridge.py")


def _default_status_path() -> Path:
    """status.json: VPLAB_STATUS → VPLAB_DEBUG_DIR → старый путь автора → ~/VPLab/debug."""
    explicit = os.environ.get("VPLAB_STATUS")
    if explicit:
        return Path(explicit)
    base = os.environ.get("VPLAB_DEBUG_DIR")
    if not base:
        legacy = r"G:\Проект_доработки_штатива\VPLab\debug"
        base = legacy if os.path.isdir(legacy) else str(Path.home() / "VPLab" / "debug")
    return Path(base) / "status.json"


DEFAULT_BRIDGE = _default_bridge_path()
STATUS_PATH = _default_status_path()


def default_python() -> str:
    """Ищет интерпретатор с bleak: VPLAB_PYTHON, известный путь, текущий, PATH."""
    candidates = [
        os.environ.get("VPLAB_PYTHON"),
        r"N:\DSH\home\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe",
        sys.executable if not getattr(sys, "frozen", False) else "",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return "python"


PYTHON_HINT = "python"


class UnrealPage(QWidget):
    def __init__(self, worker, theme) -> None:
        super().__init__()
        self.worker = worker
        self.theme = theme
        self.process: QProcess | None = None
        self.forwarding = False
        self.started_at = 0.0

        self.host = QLineEdit("127.0.0.1")
        self.port = QLineEdit("55557")
        self.rc_port = QLineEdit("30010")
        self.script = QLineEdit(DEFAULT_BRIDGE)
        self.python = QLineEdit(default_python())
        self.rate = QSlider(Qt.Horizontal)
        self.rate.setRange(20, 60)
        self.rate.setValue(60)
        self.fov = QSlider(Qt.Horizontal)
        self.fov.setRange(50, 120)
        self.fov.setValue(90)
        self.predict = QPushButton("Предсказание: ВЫКЛ")
        self.predict.setCheckable(True)
        self.predict.setChecked(False)
        self.predict.setToolTip("Компенсация задержки: угол + скорость × задержку. "
                                "На шумном pan усиливает дрожание — включайте при плавных движениях.")
        self.predict.toggled.connect(self._on_predict_toggled)
        self.mode = QComboBox()
        self.mode.addItems(["Абсолют (камера = телеметрия)", "Ноль (старт = горизонт)"])

        self.btn_check = QPushButton("Проверить мост")
        self.btn_check_rc = QPushButton("Проверить MCP")
        self.btn_run = QPushButton("Запустить трансляцию")
        self.btn_stop = QPushButton("Остановить")
        self.btn_stop.setEnabled(False)
        self.deadband = QSlider(Qt.Horizontal)
        self.deadband.setRange(0, 30)
        self.deadband.setValue(15)
        self.pan_cut = QSlider(Qt.Horizontal)
        self.pan_cut.setRange(3, 20)
        self.pan_cut.setValue(6)
        self.tilt_cut = QSlider(Qt.Horizontal)
        self.tilt_cut.setRange(3, 20)
        self.tilt_cut.setValue(6)
        self.btn_apply = QPushButton("Применить и перезапустить мост")
        self.btn_browse = QPushButton("…")
        self.btn_browse.setFixedWidth(34)

        self.lbl_conn = QLabel("—")
        self.lbl_run = QLabel("Трансляция не запущена")
        self.lbl_hint = QLabel("Мост поднимается в фоне; UE должен быть открыт с мостом на 55557")
        self.lbl_hint.setWordWrap(True)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        self.log.setFixedHeight(110)

        # монитор
        self.mon = {}
        for key, title in (("state", "Состояние"), ("rate", "Частота"), ("lat", "Задержка"),
                           ("angles", "Телеметрия → камера"), ("sigma", "Дрожание"),
                           ("pred", "Предсказание"), ("errors", "Ошибки")):
            label = QLabel("—")
            label.setObjectName("Value")
            label.setWordWrap(True)
            self.mon[key] = label

        self._build()
        self._load_settings()
        self.rate.valueChanged.connect(lambda v: self._save_settings())
        self.fov.valueChanged.connect(lambda v: self._save_settings())
        self.mode.currentIndexChanged.connect(lambda _i: self._save_settings())

        self.deadband.valueChanged.connect(self._sync_smooth_labels)
        self.pan_cut.valueChanged.connect(self._sync_smooth_labels)
        self.tilt_cut.valueChanged.connect(self._sync_smooth_labels)
        self._sync_smooth_labels()
        self.btn_check.clicked.connect(self.check_bridge)
        self.btn_check_rc.clicked.connect(self.check_remote_control)
        self.btn_run.clicked.connect(self.start_bridge)
        self.btn_stop.clicked.connect(self.stop_bridge)
        self.btn_browse.clicked.connect(self._browse)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(200)

    # ---------------- UI ----------------
    def _build(self) -> None:
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)

        conn = GlassCard("Соединение с Unreal и MCP", self.theme.appearance)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.addWidget(self._cap("Хост моста"), 0, 0)
        grid.addWidget(self.host, 0, 1)
        grid.addWidget(self._cap("Порт моста"), 0, 2)
        grid.addWidget(self.port, 0, 3)
        grid.addWidget(self._cap("Remote Control"), 1, 0)
        grid.addWidget(self.rc_port, 1, 1)
        conn.add(self._wrap(grid))
        row = QHBoxLayout()
        row.addWidget(self.btn_check)
        row.addWidget(self.btn_check_rc)
        row.addStretch(1)
        conn.add(self._wrap(row))
        conn.add(self.lbl_conn)
        col.addWidget(conn)

        params = GlassCard("Параметры трансляции телеметрии", self.theme.appearance)
        rrow = QHBoxLayout()
        rrow.addWidget(self._cap("Частота команд"))
        rrow.addWidget(self.rate, 1)
        self.lbl_rate = QLabel("60 Гц")
        self.lbl_rate.setFixedWidth(56)
        rrow.addWidget(self.lbl_rate)
        self.rate.valueChanged.connect(lambda v: self.lbl_rate.setText(f"{v} Гц"))
        params.add(self._wrap(rrow))

        frow = QHBoxLayout()
        frow.addWidget(self._cap("Угол обзора (FOV)"))
        frow.addWidget(self.fov, 1)
        self.lbl_fov = QLabel("90°")
        self.lbl_fov.setFixedWidth(56)
        frow.addWidget(self.lbl_fov)
        self.fov.valueChanged.connect(lambda v: self.lbl_fov.setText(f"{v}°"))
        params.add(self._wrap(frow))

        params.add(self._wrap(self._predict_row()))
        params.add(self.mode)

        prow = QHBoxLayout()
        prow.addWidget(self._cap("Python"))
        prow.addWidget(self.python, 1)
        params.add(self._wrap(prow))

        srow = QHBoxLayout()
        srow.addWidget(self._cap("Скрипт моста"))
        srow.addWidget(self.script, 1)
        srow.addWidget(self.btn_browse)
        params.add(self._wrap(srow))
        col.addWidget(params)

        control = GlassCard("Трансляция", self.theme.appearance)
        crow = QHBoxLayout()
        crow.addWidget(self.btn_run)
        crow.addWidget(self.btn_stop)
        crow.addStretch(1)
        control.add(self._wrap(crow))
        control.add(self.lbl_run)
        control.add(self.lbl_hint)
        col.addWidget(control)

        smooth = GlassCard("Плавность и отклик", self.theme.appearance)
        preset_row = QHBoxLayout()
        for name, db, pan, tilt in (("Стабильно", 0.22, 0.45, 0.5),
                                    ("Баланс", 0.15, 0.6, 0.6),
                                    ("Отзывчиво", 0.08, 1.0, 1.0)):
            btn = QPushButton(name)
            btn.clicked.connect(lambda _c=False, d=db, p1=pan, t1=tilt: self.apply_preset(d, p1, t1))
            preset_row.addWidget(btn)
        smooth.add(self._wrap(preset_row))

        self.lbl_db = QLabel()
        self.lbl_pan = QLabel()
        self.lbl_tilt = QLabel()
        for label, slider, hint, cap in (
                (self.lbl_db, self.deadband, "мёртвая зона: 0.00–0.30° · больше = камера стоит, но медленнее отклик · 0.15 — баланс", "Мёртвая зона"),
                (self.lbl_pan, self.pan_cut, "сглаживание pan: 0.3–2.0 · меньше = плавнее и с запаздыванием · 0.6 — для видео", "Pan"),
                (self.lbl_tilt, self.tilt_cut, "сглаживание tilt: 0.3–2.0 · меньше = плавнее · 0.6 — для видео", "Tilt")):
            row = QHBoxLayout()
            row.addWidget(self._cap(cap))
            row.addWidget(slider, 1)
            row.addWidget(label)
            smooth.add(self._wrap(row))
            note = QLabel(hint)
            note.setStyleSheet(f"color: {self.theme.appearance.p.muted}; font-size: 10px;")
            smooth.add(note)
        self.btn_apply.clicked.connect(self.restart_bridge)
        smooth.add(self.btn_apply)
        col.addWidget(smooth)

        record = GlassCard("Запись движения в Sequencer", self.theme.appearance)
        self.btn_rec = QPushButton("Начать запись")
        self.btn_rec_stop = QPushButton("Остановить запись")
        self.btn_rec_stop.setEnabled(False)
        self.btn_rec.clicked.connect(self.record_start)
        self.btn_rec_stop.clicked.connect(self.record_stop)
        rrow2 = QHBoxLayout()
        rrow2.addWidget(self.btn_rec)
        rrow2.addWidget(self.btn_rec_stop)
        rrow2.addStretch(1)
        record.add(self._wrap(rrow2))
        self.lbl_rec = QLabel("запись не идёт")
        record.add(self.lbl_rec)
        col.addWidget(record)

        monitor = GlassCard("Монитор в реальном времени", self.theme.appearance)
        mgrid = QGridLayout()
        mgrid.setHorizontalSpacing(16)
        mgrid.setVerticalSpacing(8)
        for i, (key, title) in enumerate((("state", "Состояние"), ("rate", "Частота"),
                                          ("lat", "Задержка"), ("sigma", "Дрожание"),
                                          ("angles", "Телеметрия → камера"),
                                          ("pred", "Предсказание"), ("errors", "Ошибки"))):
            cap = QLabel(title)
            cap.setStyleSheet("font-size: 11px;")
            mgrid.addWidget(cap, (i // 2) * 2, i % 2)
            mgrid.addWidget(self.mon[key], (i // 2) * 2 + 1, i % 2)
        monitor.add(self._wrap(mgrid))
        col.addWidget(monitor)

        logs = GlassCard("Журнал", self.theme.appearance)
        logs.add(self.log)
        col.addWidget(logs)
        col.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrollable(content))

    def _sync_smooth_labels(self) -> None:
        if not hasattr(self, "lbl_db"):
            return
        self.lbl_db.setText(f"{self.deadband.value()/100:.2f}°")
        self.lbl_pan.setText(f"{self.pan_cut.value()/10:.1f}")
        self.lbl_tilt.setText(f"{self.tilt_cut.value()/10:.1f}")

    def _predict_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(self.predict)
        hint = QLabel("выключено = максимально стабильная картинка")
        hint.setStyleSheet(f"color: {self.theme.appearance.p.muted}; font-size: 10px;")
        row.addWidget(hint, 1)
        return row

    def _on_predict_toggled(self, checked: bool) -> None:
        self.predict.setText("Предсказание: ВКЛ" if checked else "Предсказание: ВЫКЛ")
        self._save_settings()

    def _cap(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {self.theme.appearance.p.muted}; font-size: 11px;")
        return label

    @staticmethod
    def _wrap(layout) -> QWidget:
        widget = QWidget()
        layout.setContentsMargins(0, 0, 0, 0)
        widget.setLayout(layout)
        return widget

    def _log(self, text: str) -> None:
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")

    # ---------------- настройки ----------------
    def _load_settings(self) -> None:
        from PySide6.QtCore import QSettings
        s = QSettings("FeiyuGimbal", "Unreal")
        self.host.setText(s.value("host", "127.0.0.1", str))
        self.port.setText(s.value("port", "55557", str))
        self.rc_port.setText(s.value("rc_port", "30010", str))
        self.script.setText(s.value("script", DEFAULT_BRIDGE, str))
        self.python.setText(s.value("python", default_python(), str))
        self.rate.setValue(int(s.value("rate", 60, int)))
        self.fov.setValue(int(s.value("fov", 90, int)))
        self.predict.setChecked(s.value("predict_v2", False, bool))
        self._on_predict_toggled(self.predict.isChecked())
        self.mode.setCurrentIndex(int(s.value("mode", 0, int)))
        self.deadband.setValue(int(s.value("deadband", 15, int)))
        self.pan_cut.setValue(int(s.value("pan_cut", 6, int)))
        self.tilt_cut.setValue(int(s.value("tilt_cut", 6, int)))

    def _save_settings(self) -> None:
        from PySide6.QtCore import QSettings
        s = QSettings("FeiyuGimbal", "Unreal")
        s.setValue("host", self.host.text().strip() or "127.0.0.1")
        s.setValue("port", self.port.text().strip() or "55557")
        s.setValue("rc_port", self.rc_port.text().strip() or "30010")
        s.setValue("script", self.script.text().strip())
        s.setValue("python", self.python.text().strip())
        s.setValue("rate", self.rate.value())
        s.setValue("fov", self.fov.value())
        s.setValue("predict_v2", self.predict.isChecked())
        s.setValue("mode", self.mode.currentIndex())
        s.setValue("deadband", self.deadband.value())
        s.setValue("pan_cut", self.pan_cut.value())
        s.setValue("tilt_cut", self.tilt_cut.value())

    def apply_preset(self, deadband: float, pan: float, tilt: float) -> None:
        self.deadband.setValue(int(round(deadband * 100)))
        self.pan_cut.setValue(int(round(pan * 10)))
        self.tilt_cut.setValue(int(round(tilt * 10)))
        self._log(f"пресет: мёртвая зона {deadband:.2f}°, pan {pan:.1f}, tilt {tilt:.1f}")

    def restart_bridge(self) -> None:
        was_running = self.process is not None and self.process.state() != QProcess.NotRunning
        if was_running:
            self.stop_bridge()
        self._save_settings()
        self.start_bridge()
        self._log("настройки плавности применены")

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Скрипт моста", self.script.text(),
                                              "Python (*.py)")
        if path:
            self.script.setText(path)
            self._save_settings()

    # ---------------- проверки ----------------
    def check_bridge(self) -> None:
        host = self.host.text().strip()
        port = int(self.port.text().strip() or 0)
        try:
            with socket.create_connection((host, port), timeout=1.0) as sock:
                sock.sendall(b'{"id":1,"code":"result=1"}\n')
                sock.settimeout(1.5)
                reply = sock.recv(4096).decode("utf-8", "replace").strip()
            ok = '"ok": true' in reply
            self.lbl_conn.setText(f"Мост редактора: {'доступен' if ok else 'ответил ошибкой'}")
            self._log(f"мост {host}:{port} → {reply[:120]}")
        except Exception as exc:  # noqa: BLE001
            self.lbl_conn.setText("Мост редактора недоступен")
            self._log(f"мост {host}:{port} — ошибка: {exc}")

    def check_remote_control(self) -> None:
        host = self.host.text().strip()
        port = self.rc_port.text().strip()
        url = f"http://{host}:{port}/remote/info"
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            routes = len(data.get("HttpRoutes", []))
            self.lbl_conn.setText(f"MCP / Remote Control: {routes} маршрутов")
            self._log(f"Remote Control {url} → {routes} маршрутов")
        except Exception as exc:  # noqa: BLE001
            self.lbl_conn.setText("MCP / Remote Control недоступен")
            self._log(f"Remote Control {url} — ошибка: {exc}")

    # ---------------- трансляция ----------------
    def start_bridge(self) -> None:
        if self.process is not None and self.process.state() != QProcess.NotRunning:
            self._log("мост уже запущен")
            return
        # Если приложение уже держит BLE — не нужен отдельный мост:
        # углы уходят в UE по UDP, сглаживание делает плагин VPGimbalLink.
        if getattr(self.worker, "client", None) is not None:
            self.worker.set_telemetry_forward(True)
            self.forwarding = True
            self.btn_run.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.lbl_run.setText("Трансляция из приложения (BLE у приложения)")
            self._log("мост не нужен: углы идут из приложения в UE по UDP (55600)")
            return
        script = Path(self.script.text().strip())
        if not script.exists():
            self._log(f"скрипт не найден: {script}")
            return
        args = ["-X", "utf8", str(script), "--rate", str(self.rate.value()),
                "--fov", str(self.fov.value()),
                "--deadband", f"{self.deadband.value()/100:.2f}",
                "--pan-cutoff", f"{self.pan_cut.value()/10:.1f}",
                "--tilt-cutoff", f"{self.tilt_cut.value()/10:.1f}"]
        if not self.predict.isChecked():
            args.append("--no-predict")
        if self.mode.currentIndex() == 1:
            args.append("--zero")
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._on_finished)
        self.process.start(self.python.text().strip() or "python", args)
        self.started_at = time.time()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lbl_run.setText("Трансляция запущена")
        self._log("запуск: " + (self.python.text().strip() or "python") + " " + " ".join(args))

    def stop_bridge(self) -> None:
        if getattr(self, "forwarding", False):
            self.forwarding = False
            try:
                self.worker.set_telemetry_forward(False)
            except Exception:
                pass
            self.btn_run.setEnabled(True)
            self.btn_stop.setEnabled(False)
            self.lbl_run.setText("Трансляция остановлена")
            self._log("пересылка углов в UE выключена")
            return
        if self.process is None:
            return
        self.process.terminate()
        if not self.process.waitForFinished(3000):
            self.process.kill()
        self._log("трансляция остановлена")

    def _read_output(self) -> None:
        if self.process is None:
            return
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        for line in text.splitlines():
            if line.strip():
                self._log(line.strip())

    def _on_finished(self, code: int, _status) -> None:
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.lbl_run.setText(f"Трансляция остановлена (код {code})")

    # ---------------- монитор ----------------
    def _tick(self) -> None:
        running = self.process is not None and self.process.state() != QProcess.NotRunning
        if running and self.started_at:
            self.lbl_run.setText(f"Трансляция запущена · {int(time.time() - self.started_at)} с")
        try:
            data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = None
        if not data or not data.get("alive"):
            self.mon["state"].setText("нет данных")
            return
        age = time.time() - float(data.get("t", 0))
        if age > 3:
            self.mon["state"].setText(f"нет данных ({age:.0f} с)")
            return
        tele = data.get("tele", {})
        applied = data.get("applied", {})
        filt = data.get("filtered", {})
        pred = data.get("predicted", {})
        self.mon["state"].setText("работает · " + ("абсолют" if data.get("mode") == "absolute" else "ноль"))
        self.mon["rate"].setText(f"{data.get('rate_actual', 0):.1f} / {data.get('rate_target', 0):.0f} Гц")
        self.mon["lat"].setText(f"p50 {data.get('latency_p50_ms', 0):.0f} мс · "
                                f"p95 {data.get('latency_p95_ms', 0):.0f} мс")
        self.mon["angles"].setText(f"pan {tele.get('pan', 0):+.2f}° → yaw {applied.get('yaw', 0):+.2f}°\n"
                                   f"tilt {tele.get('tilt', 0):+.2f}° → pitch {applied.get('pitch', 0):+.2f}°")
        self.mon["sigma"].setText(f"pan {data.get('sigma_pan', 0):.2f}° · tilt {data.get('sigma_tilt', 0):.2f}°")
        self.mon["pred"].setText(f"{pred.get('pan', 0) - filt.get('pan', 0):+.2f}° pan · "
                                 f"{pred.get('tilt', 0) - filt.get('tilt', 0):+.2f}° tilt")
        self.mon["errors"].setText(str(data.get("errors", 0)))

    # ---------------- запись в Sequencer ----------------
    def _ue_call(self, code: str, timeout: float = 8.0) -> dict:
        host = self.host.text().strip() or "127.0.0.1"
        port = int(self.port.text().strip() or 55557)
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall((json.dumps({"id": 1, "code": code}) + "\n").encode())
            buf = b""
            while b"\n" not in buf:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
        return json.loads(buf.decode("utf-8", "replace").splitlines()[0])

    def record_start(self) -> None:
        try:
            reply = self._ue_call(
                "import importlib, vp_recorder as r; importlib.reload(r); "
                "result = r.start('/Game/VPLab/VP_Take', 60)")
            data = reply.get("result") or {}
            if reply.get("ok") and data.get("ok"):
                self.btn_rec.setEnabled(False)
                self.btn_rec_stop.setEnabled(True)
                self.lbl_rec.setText(f"запись идёт · каналов {data.get('channels', 0)}")
                self._log(f"запись начата: {data}")
            else:
                self.lbl_rec.setText("не удалось начать запись")
                self._log(f"запись не начата: {reply.get('error') or data}")
        except Exception as exc:  # noqa: BLE001
            self.lbl_rec.setText("мост недоступен")
            self._log(f"запись: ошибка моста {exc}")

    def record_stop(self) -> None:
        try:
            reply = self._ue_call("import vp_recorder as r; result = r.stop()")
            data = reply.get("result") or {}
            self.btn_rec.setEnabled(True)
            self.btn_rec_stop.setEnabled(False)
            if data.get("ok"):
                self.lbl_rec.setText(f"записано {data.get('keys', 0)} ключей, "
                                     f"{data.get('frames', 0)} кадров")
                self._log(f"запись остановлена: {data}")
            else:
                self.lbl_rec.setText("запись не шла")
                self._log(f"запись: {data}")
        except Exception as exc:  # noqa: BLE001
            self.lbl_rec.setText("мост недоступен")
            self._log(f"запись: ошибка моста {exc}")

    # ---------------- тема ----------------
    def apply_theme(self) -> None:
        for card in self.findChildren(GlassCard):
            card.set_appearance(self.theme.appearance)
        self.update()

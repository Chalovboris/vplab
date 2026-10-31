# -*- coding: utf-8 -*-
"""Мост SCORP-Mini 2 -> камера UE (v4): предсказание, 60 Гц, телеметрия отладки.

Возможности:
  • постоянное TCP-соединение с редактором (без скачков задержки);
  • фильтр One Euro по каждой оси (tilt отдельно — он квантован 1°);
  • предсказание на измеренную задержку: угол + скорость × p50, компенсирует лаг;
  • абсолютный режим (камера = телеметрия) либо --zero (старт = горизонт);
  • статус в JSON для live-панели и CSV-лог для разбора.

Запуск:
  python gimbal_ue_bridge.py --rate 60 --fov 90            # абсолют + предсказание
  python gimbal_ue_bridge.py --rate 60 --fov 90 --no-predict
  python gimbal_ue_bridge.py --rate 60 --zero              # старт в горизонте
  python gimbal_ue_bridge.py --synthetic                   # без штатива
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import socket
import statistics
import threading
import time

from bleak import BleakClient, BleakScanner

NOTIFY = "0000ff02-0000-1000-8000-00805f9b34fb"
UE_HOST, UE_PORT = "127.0.0.1", 55557
PAN_CUTOFF = None
TILT_CUTOFF = None
USE_TCP_CAMERA = False  # True = двигать камеру напрямую (без пружины UE)
UDP_TARGET = os.environ.get("VPGIMBAL_UDP", "127.0.0.1:55600")


def _debug_dir() -> str:
    """Каталог статуса/CSV: VPLAB_DEBUG_DIR, старый путь автора или ~/VPLab/debug."""
    env = os.environ.get("VPLAB_DEBUG_DIR")
    if env:
        return env
    legacy = r"G:\Проект_доработки_штатива\VPLab\debug"
    if os.path.isdir(legacy):
        return legacy
    return os.path.join(os.path.expanduser("~"), "VPLab", "debug")


OUT_DIR = _debug_dir()
try:
    os.makedirs(OUT_DIR, exist_ok=True)
except OSError:
    pass
STATUS_JSON = os.path.join(OUT_DIR, "status.json")
CSV_PATH = os.path.join(OUT_DIR, "bridge_log.csv")


def crc16(d: bytes) -> int:
    c = 0
    for b in d:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def s16(lo: int, hi: int) -> int:
    v = lo | (hi << 8)
    return v - 0x10000 if v & 0x8000 else v


class OneEuro:
    def __init__(self, min_cutoff: float = 1.6, beta: float = 0.08, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.x_prev: float | None = None
        self.dx_prev = 0.0
        self.t_prev: float | None = None
        self.velocity = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, t: float) -> float:
        if self.x_prev is None or self.t_prev is None:
            self.x_prev, self.t_prev = x, t
            return x
        dt = max(1e-4, t - self.t_prev)
        dx = (x - self.x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1 - a_d) * self.dx_prev
        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1 - a) * self.x_prev
        self.x_prev, self.dx_prev, self.t_prev = x_hat, dx_hat, t
        self.velocity = dx_hat
        return x_hat


class Telemetry:
    def __init__(self) -> None:
        self.buf = bytearray()
        self.pan = self.tilt = self.roll = 0.0
        self.stamp = 0.0
        self.frames = 0
        self.bad_crc = 0
        self.tilt_int = True

    def feed(self, chunk: bytes) -> None:
        self.buf.extend(chunk)
        while True:
            i = self.buf.find(b"\xa5\x5a")
            if i < 0:
                self.buf.clear()
                return
            if i:
                del self.buf[:i]
            if len(self.buf) < 9:
                return
            ln = self.buf[7] | (self.buf[8] << 8)
            end = 9 + ln
            if len(self.buf) < end + 2:
                return
            if crc16(bytes(self.buf[2:end])) == (self.buf[end] | (self.buf[end + 1] << 8)):
                cid = self.buf[4] | ((self.buf[5] & 0x1F) << 8)
                d = bytes(self.buf[9:end])
                if cid == 0x1E and len(d) >= 16:
                    self.tilt = s16(d[1], d[2]) / 100.0
                    self.roll = s16(d[3], d[4]) / 100.0
                    self.pan = s16(d[5], d[6]) / 100.0
                    self.stamp = time.time()
                    self.frames += 1
                    if self.frames > 20 and abs(self.tilt - round(self.tilt)) > 0.001:
                        self.tilt_int = False
                del self.buf[:end + 2]
            else:
                self.bad_crc += 1
                del self.buf[:1]


class UeLink:
    def __init__(self) -> None:
        self.sock: socket.socket | None = None
        self.lock = threading.Lock()
        self.pending: dict[int, tuple[float, float]] = {}
        self.latency: list[float] = []
        self.replies = 0
        self.errors = 0
        self.last_error = ""
        self.last_applied: dict = {}

    def connect(self) -> bool:
        try:
            sock = socket.create_connection((UE_HOST, UE_PORT), timeout=2.0)
            sock.settimeout(None)
            self.sock = sock
            threading.Thread(target=self._read_loop, args=(sock,), daemon=True).start()
            return True
        except Exception:
            self.sock = None
            return False

    def _read_loop(self, sock: socket.socket) -> None:
        buf = b""
        while True:
            try:
                chunk = sock.recv(65536)
            except Exception:
                return
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line.decode("utf-8", errors="replace"))
                except Exception:
                    continue
                if not msg.get("ok"):
                    self.errors += 1
                    self.last_error = str(msg.get("error", ""))[:200]
                    continue
                self.replies += 1
                res = msg.get("result") or {}
                if isinstance(res, dict):
                    self.last_applied = res
                    tag = res.get("tag")
                    t_apply = res.get("t")
                    if isinstance(tag, int) and tag in self.pending and t_apply:
                        t_tele, _ = self.pending.pop(tag)
                        sample = (float(t_apply) - t_tele) * 1000.0
                        # отбрасываем выбросы: паузы телеметрии и потерянные теги
                        if 0.0 <= sample <= 400.0:
                            self.latency.append(sample)
                        if len(self.latency) > 1200:
                            del self.latency[:400]

    def send(self, code: str, tag: int | None = None, t_tele: float = 0.0) -> bool:
        if self.sock is None:
            return False
        payload = (json.dumps({"id": 1, "code": code}) + "\n").encode()
        try:
            with self.lock:
                self.sock.sendall(payload)
            if tag is not None:
                self.pending[tag] = (t_tele, time.time())
                if len(self.pending) > 200:
                    for key in sorted(self.pending)[:100]:
                        self.pending.pop(key, None)
            return True
        except Exception:
            self.sock = None
            return False

    def latency_stats(self) -> tuple[float, float]:
        if not self.latency:
            return 0.0, 0.0
        recent = self.latency[-400:]
        p50 = statistics.median(recent)
        p95 = sorted(recent)[int(len(recent) * 0.95) - 1]
        return p50, p95


DEADBAND_DEG = 0.15  # переопределяется --deadband
_last_sent = {"pan": None, "tilt": None}


def deadband(axis: str, value: float) -> float:
    """Не отправляем микроколебания: держим прошлое значение, пока шаг меньше порога."""
    prev = _last_sent.get(axis)
    if prev is not None and abs(value - prev) < DEADBAND_DEG:
        return prev
    _last_sent[axis] = value
    return value


def ue_code(pan: float, tilt: float, roll: float, tag: int) -> str:
    return (f"import vp_camera_driver as d; "
            f"result = d.set_angles({pan:.3f}, {tilt:.3f}, {roll:.3f}, {tag})")


_udp_sock = None
_udp_addr = None


def send_udp(pan: float, tilt: float, roll: float) -> None:
    """Дублирует углы в UDP — их принимает плагин VPGimbalLink внутри UE."""
    global _udp_sock, _udp_addr
    if not UDP_TARGET or UDP_TARGET.lower() == "off":
        return
    try:
        if _udp_sock is None:
            host, _, port = UDP_TARGET.partition(":")
            _udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            _udp_sock.setblocking(False)
            _udp_addr = (host or "127.0.0.1", int(port or 55600))
        payload = ('{"pan": %.3f, "tilt": %.3f, "roll": %.3f, "t": %.3f}'
                   % (pan, tilt, roll, time.time())).encode()
        _udp_sock.sendto(payload, _udp_addr)
    except Exception:
        pass


def write_status(payload: dict) -> None:
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        tmp = STATUS_JSON + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp, STATUS_JSON)
    except Exception:
        pass


def csv_writer():
    os.makedirs(OUT_DIR, exist_ok=True)
    new = not os.path.exists(CSV_PATH)
    handle = open(CSV_PATH, "a", newline="", encoding="utf-8")
    writer = csv.writer(handle)
    if new:
        writer.writerow(["t", "pan", "tilt", "roll", "yaw", "pitch", "pred_pan", "pred_tilt",
                         "lat_p50", "lat_p95", "cmd_rate", "sigma_pan", "sigma_tilt", "errors"])
    return handle, writer


class Predictor:
    """Компенсация задержки: угол + скорость × прогноз, с ограничением."""

    def __init__(self, enabled: bool = True, max_ms: float = 160.0) -> None:
        self.enabled = enabled
        self.max_ms = max_ms

    def apply(self, value: float, velocity: float, latency_ms: float) -> float:
        if not self.enabled or latency_ms <= 0:
            return value
        horizon = min(latency_ms, self.max_ms) / 1000.0
        return value + velocity * horizon


async def run(link: UeLink, rate: float, fov: float, synthetic_mode: bool,
              zero_mode: bool, predict: bool, csv_every: float = 0.1) -> int:
    link.send(f"import vp_camera_driver as d; result = d.set_fov({fov})")
    await asyncio.sleep(0.3)

    tele = Telemetry()
    zero = ZeroRef()
    pan_cut = PAN_CUTOFF if PAN_CUTOFF else 0.6
    tilt_cut = TILT_CUTOFF if TILT_CUTOFF else 0.6
    filters = (OneEuro(pan_cut, 0.03), OneEuro(tilt_cut, 0.025), OneEuro(0.8, 0.04))
    predictor = Predictor(predict)
    counter = [0]
    period = 1.0 / rate
    started = time.time()

    if synthetic_mode:
        source = None
        print(f"СИНТЕТИКА: {rate} Гц, предсказание={predict}, FOV={fov}")
    else:
        device = await BleakScanner.find_device_by_filter(
            lambda d, a: "FY_SCORP" in (d.name or a.local_name or ""), timeout=20)
        if device is None:
            print("гимбал не найден: спит или BLE занят телефоном")
            return 2
        source = BleakClient(device, timeout=25)
        await source.connect()
        await source.start_notify(NOTIFY, lambda _s, d: tele.feed(bytes(d)))
        print(f"BLE: {device.name}; режим: {'НОЛЬ' if zero_mode else 'АБСОЛЮТ'}; "
              f"{rate} Гц; предсказание={predict}; FOV={fov}", flush=True)
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if tele.stamp and time.time() - tele.stamp < 0.4:
                break
            await asyncio.sleep(0.05)
        if zero_mode:
            zero.capture(tele.pan, tele.tilt, tele.roll)
            print(f"НОЛЬ: pan={zero.pan:+.2f} tilt={zero.tilt:+.2f}", flush=True)
        else:
            print(f"АБСОЛЮТ: pan={tele.pan:+.2f} tilt={tele.tilt:+.2f} "
                  f"roll={tele.roll:+.2f}", flush=True)

    handle, writer = csv_writer()
    recent_pan: list[float] = []
    recent_tilt: list[float] = []
    sent_before = 0
    last_report = time.time()
    last_csv = 0.0
    last_status = 0.0
    next_tick = time.time()

    try:
        while True:
            next_tick += period
            now = time.time()
            if synthetic_mode:
                t = now - started
                pan = 25.0 * math.sin(t * 0.7)
                tilt = 8.0 * math.sin(t * 0.45)
                roll = 0.0
                tele.pan, tele.tilt, tele.roll = pan, tilt, roll
                tele.stamp = now
                tele.frames += 1
            elif now - tele.stamp > 1.5:
                write_status({"alive": False, "reason": "нет телеметрии", "t": now})
                await asyncio.sleep(0.2)
                continue

            if zero_mode:
                dpan, dtilt, droll = zero.deltas(tele.pan, tele.tilt, tele.roll)
            else:
                dpan, dtilt, droll = tele.pan, tele.tilt, tele.roll

            fpan = filters[0](dpan, now)
            ftilt = filters[1](dtilt, now)
            froll = filters[2](droll, now)
            p50, p95 = link.latency_stats()
            ppan = predictor.apply(fpan, filters[0].velocity, p50)
            ptilt = predictor.apply(ftilt, filters[1].velocity, p50)
            proll = predictor.apply(froll, filters[2].velocity, p50)

            ppan = deadband("pan", ppan)
            ptilt = deadband("tilt", ptilt)
            counter[0] += 1
            if USE_TCP_CAMERA:
                link.send(ue_code(ppan, ptilt, proll, counter[0]), counter[0], tele.stamp)
            send_udp(ppan, ptilt, proll)

            recent_pan.append(ppan)
            recent_tilt.append(ptilt)
            if len(recent_pan) > 180:
                del recent_pan[:90]
                del recent_tilt[:90]

            sigma_pan = statistics.pstdev(recent_pan[-90:]) if len(recent_pan) > 3 else 0.0
            sigma_tilt = statistics.pstdev(recent_tilt[-90:]) if len(recent_tilt) > 3 else 0.0
            if now - last_status >= 0.08:
                last_status = now
                cmd_rate = (counter[0] - sent_before) / max(1e-3, now - last_report)
                status = {
                    "alive": True, "t": now, "mode": ("zero" if zero_mode else "absolute"),
                    "rate_target": rate, "rate_actual": round(cmd_rate, 1),
                    "tele": {"pan": round(tele.pan, 2), "tilt": round(tele.tilt, 2),
                             "roll": round(tele.roll, 2)},
                    "applied": {"yaw": round(-ppan, 2), "pitch": round(ptilt, 2),
                                "roll": round(-proll, 2)},
                    "predicted": {"pan": round(ppan, 2), "tilt": round(ptilt, 2)},
                    "filtered": {"pan": round(fpan, 2), "tilt": round(ftilt, 2)},
                    "latency_p50_ms": round(p50, 1), "latency_p95_ms": round(p95, 1),
                    "sigma_pan": round(sigma_pan, 3), "sigma_tilt": round(sigma_tilt, 3),
                    "ble_frames": tele.frames, "errors": link.errors,
                    "predict": predict, "tilt_quantized": tele.tilt_int,
                }
                write_status(status)

            if now - last_report >= 1.0:
                cmd_rate = (counter[0] - sent_before) / (now - last_report)
                sent_before = counter[0]
                last_report = now
                print(f"[{time.strftime('%H:%M:%S')}] pan={tele.pan:+7.2f} tilt={tele.tilt:+6.2f} "
                      f"-> yaw={-ppan:+7.2f} pitch={ptilt:+6.2f} | {cmd_rate:4.1f} Гц | "
                      f"p50={p50:5.1f} p95={p95:5.1f} мс | σ={sigma_pan:4.2f}/{sigma_tilt:4.2f}° | "
                      f"err={link.errors}", flush=True)

            if now - last_csv >= csv_every:
                last_csv = now
                try:
                    writer.writerow([round(now, 3), round(tele.pan, 2), round(tele.tilt, 2),
                                     round(tele.roll, 2), round(-ppan, 2), round(ptilt, 2),
                                     round(ppan - fpan, 3), round(ptilt - ftilt, 3),
                                     round(p50, 1), round(p95, 1), round(counter[0], 0),
                                     round(sigma_pan if recent_pan else 0, 3),
                                     round(sigma_tilt if recent_tilt else 0, 3), link.errors])
                    handle.flush()
                except Exception:
                    pass

            delay = next_tick - time.time()
            if delay > 0.0015:
                await asyncio.sleep(delay - 0.001)
            elif delay > 0:
                await asyncio.sleep(0)
            else:
                next_tick = time.time()  # догоняем, если отстали
    finally:
        handle.close()
        if source is not None:
            try:
                await source.disconnect()
            except Exception:
                pass


class ZeroRef:
    def __init__(self) -> None:
        self.pan = self.tilt = self.roll = 0.0
        self.pan_unwrapped = self.pan_last = 0.0
        self.ready = False

    def capture(self, pan: float, tilt: float, roll: float) -> None:
        self.pan, self.tilt, self.roll = pan, tilt, roll
        self.pan_unwrapped = self.pan_last = pan
        self.ready = True

    def deltas(self, pan: float, tilt: float, roll: float) -> tuple[float, float, float]:
        step = pan - self.pan_last
        if step > 180.0:
            step -= 360.0
        elif step < -180.0:
            step += 360.0
        self.pan_unwrapped += step
        self.pan_last = pan
        return (self.pan_unwrapped - self.pan, tilt - self.tilt, roll - self.roll)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=float, default=60.0)
    parser.add_argument("--fov", type=float, default=90.0)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--zero", action="store_true")
    parser.add_argument("--no-predict", action="store_true")
    parser.add_argument("--deadband", type=float, default=None, help="мёртвая зона, градусы")
    parser.add_argument("--pan-cutoff", type=float, default=None, help="сглаживание pan (меньше = плавнее)")
    parser.add_argument("--tilt-cutoff", type=float, default=None, help="сглаживание tilt")
    parser.add_argument("--tcp-camera", action="store_true",
                        help="двигать камеру напрямую по TCP (обходит кинематографичное сглаживание UE)")
    args = parser.parse_args()
    global DEADBAND_DEG, PAN_CUTOFF, TILT_CUTOFF, USE_TCP_CAMERA
    USE_TCP_CAMERA = bool(args.tcp_camera)
    if args.deadband is not None:
        DEADBAND_DEG = max(0.0, args.deadband)
    if args.pan_cutoff is not None:
        PAN_CUTOFF = max(0.2, args.pan_cutoff)
    if args.tilt_cutoff is not None:
        TILT_CUTOFF = max(0.2, args.tilt_cutoff)
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)  # точность таймера 1 мс (иначе ~31 Гц)
    except Exception:
        pass
    os.makedirs(OUT_DIR, exist_ok=True)
    link = UeLink()
    if not link.connect():
        print("мост редактора недоступен: запустите UE (порт 55557)")
        return 3
    try:
        return asyncio.run(run(link, args.rate, args.fov, args.synthetic,
                               args.zero, not args.no_predict))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

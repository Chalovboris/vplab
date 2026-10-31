# -*- coding: utf-8 -*-
"""Мост внутри Unreal Editor: TCP-сервер, исполняющий Python в контексте редактора.

Запускается при старте редактора:
  UnrealEditor.exe Project.uproject -ExecutePythonScript="<этот файл>"

Протокол: одна JSON-строка на запрос, ответ — JSON-строка.
  {"id": 1, "code": "result = 1+1", "timeout": 30}
  -> {"id": 1, "ok": true, "result": 2, "stdout": "..."}

Порт: 127.0.0.1:55557 (UE_BRIDGE_PORT).
"""
import io
import json
import os
import queue
import socket
import sys
import threading
import traceback

import unreal

HOST = "127.0.0.1"
PORT = int(os.environ.get("UE_BRIDGE_PORT", "55557"))


def _log_path() -> str:
    """Лог рядом с проектом; при отсутствии unreal — рядом со скриптом."""
    try:
        saved = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir())
        return os.path.join(saved, "MCP", "bridge.log")
    except Exception:  # noqa: BLE001
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "bridge.log")


LOG = _log_path()

JOBS: "queue.Queue" = queue.Queue()


def log(text: str) -> None:
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except Exception:
        pass


def _drain(delta_seconds: float) -> None:
    """Выполняет одну задачу за тик — уже в главном потоке редактора."""
    try:
        job = JOBS.get_nowait()
    except queue.Empty:
        return
    try:
        job()
    except Exception:
        log("job failed: " + traceback.format_exc())


def execute(code: str):
    """Кладёт код в очередь game thread и ждёт результат."""
    box = {}
    done = threading.Event()

    def job():
        buffer = io.StringIO()
        old = sys.stdout
        try:
            sys.stdout = buffer
            scope = {"unreal": unreal, "__name__": "__ue_bridge__"}
            exec(compile(code, "<ue_bridge>", "exec"), scope)
            box["result"] = scope.get("result")
            box["ok"] = True
        except Exception:
            box["ok"] = False
            box["error"] = traceback.format_exc()
        finally:
            sys.stdout = old
            box["stdout"] = buffer.getvalue()
            done.set()

    JOBS.put(job)
    if not done.wait(60):
        return {"ok": False, "error": "таймаут выполнения в game thread", "stdout": ""}

    payload = {"ok": box.get("ok", False), "stdout": box.get("stdout", "")}
    if "error" in box:
        payload["error"] = box["error"]
    if "result" in box:
        try:
            json.dumps(box["result"])
            payload["result"] = box["result"]
        except TypeError:
            payload["result"] = repr(box["result"])
    return payload


def serve_client(conn: socket.socket) -> None:
    conn.settimeout(120)
    buffer = b""
    try:
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    request = json.loads(line.decode("utf-8", errors="replace"))
                except Exception as exc:  # noqa: BLE001
                    conn.sendall((json.dumps({"ok": False, "error": f"bad json: {exc}"}) + "\n").encode())
                    continue
                code = request.get("code", "")
                response = execute(code)
                response["id"] = request.get("id")
                conn.sendall((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        log(f"client error: {exc!r}")
    finally:
        try:
            conn.close()
        except Exception:
            pass


def server_loop() -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(4)
    log(f"bridge listening on {HOST}:{PORT}")
    while True:
        try:
            conn, addr = srv.accept()
            log(f"client {addr}")
            threading.Thread(target=serve_client, args=(conn,), daemon=True).start()
        except Exception as exc:  # noqa: BLE001
            log(f"accept error: {exc!r}")


os.makedirs(os.path.dirname(LOG), exist_ok=True)
log("ue_bridge starting")
try:
    unreal.register_slate_post_tick_callback(_drain)
    log("game-thread ticker registered")
except Exception as exc:  # noqa: BLE001
    log(f"ticker registration failed: {exc!r}")
threading.Thread(target=server_loop, daemon=True).start()
log("ue_bridge started")
print("ue_bridge listening on %s:%s" % (HOST, PORT))

# -*- coding: utf-8 -*-
"""MCP-сервер для Unreal Engine 5.8 (stdio JSON-RPC).

Два бэкенда:
  1) HEADLESS — UnrealEditor-Cmd.exe с PythonScriptPlugin: выполняет произвольный Python
     в контексте проекта (~10–15 с на вызов, работает всегда, без GUI);
  2) LIVE — Remote Control API (127.0.0.1:30010): ping, describe, свойства и вызовы функций
     в уже запущенном редакторе. Требует включённого «Allow Any Remote Function Call».

Инструменты: ping, status, python, console, list_actors, spawn_actor, get_property,
set_property, call_function, describe, livelink, start_editor.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

UE_ROOT = Path(os.environ.get("UE_ROOT", r"N:\Epic Launcher\UE_5.8"))
PROJECT = Path(os.environ.get("UE_PROJECT",
                              r"G:\Проект_доработки_штатива\UE_LiveLink\SCORP_LiveLink.uproject"))
CMD_EXE = UE_ROOT / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
EDITOR_EXE = UE_ROOT / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe"
RC_HOST = os.environ.get("UE_RC_HOST", "127.0.0.1")
RC_PORT = int(os.environ.get("UE_RC_PORT", "30010"))
SAVED = PROJECT.parent / "Saved" / "MCP"
SAVED.mkdir(parents=True, exist_ok=True)

SERVER_NAME = "unreal-mcp"
SERVER_VERSION = "1.0.0"


def log(msg: str) -> None:
    print(f"[unreal-mcp] {msg}", file=sys.stderr, flush=True)


# ---------------- Remote Control (live) ----------------
def rc(method: str, path: str, body: dict | None = None, timeout: float = 20.0):
    url = f"http://{RC_HOST}:{RC_PORT}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"raw": raw}


# ---------------- Headless Python ----------------
def run_headless(code: str, timeout: float = 180.0) -> dict:
    token = uuid.uuid4().hex[:10]
    script = SAVED / f"mcp_{token}.py"
    result = SAVED / f"mcp_{token}.json"
    wrapper = f'''
import json, os, traceback
import unreal

OUT = r"{result}"
result = None
try:
{chr(10).join("    " + line for line in code.strip().splitlines())}
except Exception:
    result = {{"error": traceback.format_exc()}}

with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(result, fh, ensure_ascii=False, default=str)
'''
    script.write_text(wrapper, encoding="utf-8")
    started = time.time()
    proc = subprocess.run(
        [str(CMD_EXE), str(PROJECT), "-run=pythonscript", f"-script={script}",
         "-unattended", "-nosplash", "-nullrhi", "-stdout"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    elapsed = round(time.time() - started, 1)
    if not result.exists():
        tail = "\n".join((proc.stdout or "").splitlines()[-15:])
        return {"ok": False, "error": "скрипт не вернул результат", "elapsed_s": elapsed,
                "exit_code": proc.returncode, "log_tail": tail}
    data = json.loads(result.read_text(encoding="utf-8"))
    return {"ok": True, "elapsed_s": elapsed, "result": data}


def tool_result(text) -> dict:
    return {"content": [{"type": "text",
                         "text": text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=1)}]}


def tool_error(text: str) -> dict:
    res = tool_result(text)
    res["isError"] = True
    return res


TOOLS = [
    {"name": "ue_ping", "description": "Проверить живой редактор (Remote Control API).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ue_status", "description": "Состояние проекта: движок, проект, карта, число актёров (headless).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ue_python", "description": "Выполнить Python в контексте проекта (headless, ~12 с). Результат верните в result.",
     "inputSchema": {"type": "object", "properties": {
         "code": {"type": "string"}, "timeout_sec": {"type": "number"}}, "required": ["code"]}},
    {"name": "ue_console", "description": "Выполнить консольную команду UE через headless Python.",
     "inputSchema": {"type": "object", "properties": {"command": {"type": "string"}},
                     "required": ["command"]}},
    {"name": "ue_list_actors", "description": "Актёры уровня (headless).",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "number"}, "class_filter": {"type": "string"}}}},
    {"name": "ue_spawn_actor", "description": "Заспавнить актёра из ассета в точке (headless).",
     "inputSchema": {"type": "object", "properties": {
         "asset_path": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"},
         "z": {"type": "number"}, "label": {"type": "string"}}, "required": ["asset_path"]}},
    {"name": "ue_get_property", "description": "Прочитать свойство живого объекта (Remote Control).",
     "inputSchema": {"type": "object", "properties": {
         "object_path": {"type": "string"}, "property_name": {"type": "string"}},
         "required": ["object_path", "property_name"]}},
    {"name": "ue_set_property", "description": "Записать свойство живого объекта (Remote Control).",
     "inputSchema": {"type": "object", "properties": {
         "object_path": {"type": "string"}, "property_name": {"type": "string"}, "value": {}},
         "required": ["object_path", "property_name", "value"]}},
    {"name": "ue_call_function", "description": "Вызвать функцию живого объекта (Remote Control; нужен Allow Any Remote Function Call).",
     "inputSchema": {"type": "object", "properties": {
         "object_path": {"type": "string"}, "function_name": {"type": "string"},
         "parameters": {"type": "object"}}, "required": ["object_path", "function_name"]}},
    {"name": "ue_describe", "description": "Описание объекта (свойства и функции) через Remote Control.",
     "inputSchema": {"type": "object", "properties": {"object_path": {"type": "string"}},
                     "required": ["object_path"]}},
    {"name": "ue_livelink", "description": "Источники LiveLink в проекте (headless).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ue_start_editor", "description": "Запустить редактор UE с открытым проектом (для live-режима).",
     "inputSchema": {"type": "object", "properties": {}}},
]


def handle(name: str, args: dict) -> dict:
    if name == "ue_ping":
        try:
            info = rc("GET", "/remote/info", timeout=5)
            return tool_result({"ok": True, "routes": len(info.get("HttpRoutes", [])),
                                "host": f"{RC_HOST}:{RC_PORT}"})
        except Exception as exc:  # noqa: BLE001
            return tool_error(f"живой редактор недоступен ({RC_HOST}:{RC_PORT}): {exc}")

    if name == "ue_status":
        return tool_result(run_headless("""
world = unreal.EditorLevelLibrary.get_editor_world()
actors = unreal.EditorLevelLibrary.get_all_level_actors()
result = {"engine": unreal.SystemLibrary.get_engine_version(),
          "project": unreal.Paths.get_project_file_path(),
          "map": world.get_name() if world else None,
          "actors": len(actors)}
"""))

    if name == "ue_python":
        return tool_result(run_headless(args["code"], float(args.get("timeout_sec", 180))))

    if name == "ue_console":
        command = args["command"]
        return tool_result(run_headless(f"""
try:
    unreal.SystemLibrary.execute_console_command(None, {command!r})
    result = {{"command": {command!r}, "sent": True}}
except Exception as exc:
    result = {{"command": {command!r}, "error": str(exc)}}
"""))

    if name == "ue_list_actors":
        limit = int(args.get("limit", 50))
        flt = args.get("class_filter", "")
        return tool_result(run_headless(f"""
actors = unreal.EditorLevelLibrary.get_all_level_actors()
out = []
for a in actors:
    cls = a.get_class().get_name()
    if {flt!r} and {flt!r}.lower() not in cls.lower():
        continue
    loc = a.get_actor_location()
    out.append({{"name": a.get_name(), "class": cls,
                 "x": round(loc.x, 1), "y": round(loc.y, 1), "z": round(loc.z, 1)}})
result = {{"count": len(out), "actors": out[:{limit}]}}
"""))

    if name == "ue_spawn_actor":
        asset = args["asset_path"]
        x, y, z = args.get("x", 0), args.get("y", 0), args.get("z", 0)
        label = args.get("label", "")
        return tool_result(run_headless(f"""
asset = unreal.EditorAssetLibrary.load_asset({asset!r})
if asset is None:
    result = {{"error": "asset not found: " + {asset!r}}}
else:
    actor = unreal.EditorLevelLibrary.spawn_actor_from_object(
        asset, unreal.Vector({x}, {y}, {z}), unreal.Rotator(0, 0, 0))
    if actor and {label!r}:
        actor.set_actor_label({label!r})
    result = {{"spawned": actor.get_name() if actor else None}}
"""))

    if name == "ue_get_property":
        return tool_result(rc("PUT", "/remote/object/property", {
            "objectPath": args["object_path"], "propertyName": args["property_name"],
            "access": "READ"}))

    if name == "ue_set_property":
        return tool_result(rc("PUT", "/remote/object/property", {
            "objectPath": args["object_path"], "propertyName": args["property_name"],
            "access": "WRITE", "value": args["value"]}))

    if name == "ue_call_function":
        return tool_result(rc("PUT", "/remote/object/call", {
            "objectPath": args["object_path"], "functionName": args["function_name"],
            "parameters": args.get("parameters", {}), "generateTransaction": False}))

    if name == "ue_describe":
        return tool_result(rc("PUT", "/remote/object/describe", {"objectPath": args["object_path"]}))

    if name == "ue_livelink":
        return tool_result(run_headless("""
subjects = []
info = {}
try:
    lib = unreal.LiveLinkBlueprintLibrary
    if hasattr(lib, "get_livelink_subjects"):
        for key in lib.get_livelink_subjects():
            subjects.append(str(key))
    if hasattr(lib, "number_of_subjects"):
        info["count"] = lib.number_of_subjects()
except Exception as exc:
    info["error_library"] = str(exc)

try:
    subsys = unreal.get_editor_subsystem(unreal.LiveLinkDeviceSubsystem)
    if hasattr(subsys, "get_devices"):
        info["devices"] = [str(d) for d in subsys.get_devices()]
except Exception as exc:
    info["error_device_subsystem"] = str(exc)

result = {"subjects": subjects, "info": info}
"""))

    if name == "ue_start_editor":
        # мост поднимается из Content/Python/init_unreal.py при старте редактора
        args = [str(EDITOR_EXE), str(PROJECT), "-log", "-nosplash"]
        subprocess.Popen(args)
        bridge_file = PROJECT.parent / "Content" / "Python" / "init_unreal.py"
        return tool_result({"started": True, "project": str(PROJECT),
                            "camera_bridge": bridge_file.exists(),
                            "hint": "подождите 40–60 с, затем ue_ping; мост камеры на 127.0.0.1:55557"})

    return tool_error(f"неизвестный инструмент: {name}")


def main() -> int:
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = msg.get("method")
        msg_id = msg.get("id")
        if method == "initialize":
            print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": {
                "protocolVersion": msg.get("params", {}).get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": f"UE 5.8: headless Python + Remote Control API. Проект: {PROJECT}"}}),
                flush=True)
        elif method == "tools/list":
            print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}), flush=True)
        elif method == "tools/call":
            params = msg.get("params", {})
            try:
                result = handle(params.get("name", ""), params.get("arguments") or {})
            except Exception as exc:  # noqa: BLE001
                result = tool_error(f"{type(exc).__name__}: {exc}")
            print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}), flush=True)
        elif msg_id is not None:
            print(json.dumps({"jsonrpc": "2.0", "id": msg_id,
                              "error": {"code": -32601, "message": f"method not found: {method}"}}),
                  flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

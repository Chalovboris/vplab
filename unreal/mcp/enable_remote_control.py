# -*- coding: utf-8 -*-
"""Включает Allow Any Remote Function Call и сохраняет конфиг (запускается при старте редактора)."""
import json
import os
import traceback

import unreal

MARKER = r"G:\Проект_доработки_штатива\UE_LiveLink\Saved\MCP\rc_enable.json"
os.makedirs(os.path.dirname(MARKER), exist_ok=True)
info = {"steps": []}
try:
    settings = unreal.get_default_object(unreal.RemoteControlSettings)
    info["object"] = str(settings)
    for prop in ("b_allow_any_remote_function_call", "allow_any_remote_function_call"):
        try:
            current = settings.get_editor_property(prop)
            info["steps"].append(f"read {prop}={current}")
            settings.set_editor_property(prop, True)
            info["steps"].append(f"set {prop}=True")
            break
        except Exception as exc:  # noqa: BLE001
            info["steps"].append(f"prop {prop}: {exc}")
    for prop in ("b_security_settings_reviewed", "security_settings_reviewed"):
        try:
            settings.set_editor_property(prop, True)
            info["steps"].append(f"set {prop}=True")
            break
        except Exception as exc:  # noqa: BLE001
            info["steps"].append(f"prop {prop}: {exc}")
    unreal.SystemLibrary.execute_console_command(None, "SaveConfig")
    info["steps"].append("SaveConfig sent")
except Exception:
    info["error"] = traceback.format_exc()

with open(MARKER, "w", encoding="utf-8") as fh:
    json.dump(info, fh, ensure_ascii=False, indent=1)
print(json.dumps(info, ensure_ascii=False))

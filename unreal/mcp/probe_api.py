# -*- coding: utf-8 -*-
"""Разведка: какие классы RemoteControl доступны из Python и где лежат настройки."""
import json
import os

import unreal

MARKER = r"G:\Проект_доработки_штатива\UE_LiveLink\Saved\MCP\probe_api.json"
os.makedirs(os.path.dirname(MARKER), exist_ok=True)

names = [n for n in dir(unreal) if "RemoteControl" in n or "Remote" in n]
info = {"remote_names": names[:120]}

for candidate in names:
    try:
        obj = getattr(unreal, candidate)
        if isinstance(obj, type) and issubclass(obj, unreal.Object):
            try:
                default = unreal.get_default_object(obj)
                info.setdefault("defaults", {})[candidate] = str(default)
            except Exception as exc:  # noqa: BLE001
                info.setdefault("no_default", {})[candidate] = str(exc)
    except Exception:
        pass

try:
    info["sections"] = [str(x) for x in unreal.SystemLibrary.get_console_variable_names()]
except Exception as exc:  # noqa: BLE001
    info["sections_error"] = str(exc)

with open(MARKER, "w", encoding="utf-8") as fh:
    json.dump(info, fh, ensure_ascii=False, indent=1)
print("probe written")

# -*- coding: utf-8 -*-
"""Стартовый скрипт проекта: драйвер камеры + in-editor TCP-мост (127.0.0.1:55557).

Кладётся в <Project>/Content/Python/init_unreal.py. Пути вычисляются от каталога
проекта, поэтому работают на любой машине (мост ожидается в <Project>/mcp/).
"""
import os
import sys

import unreal

PROJECT_DIR = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
CONTENT_PY = os.path.join(PROJECT_DIR, "Content", "Python")
BRIDGE_DIR = os.path.join(PROJECT_DIR, "mcp")

for path in (BRIDGE_DIR, CONTENT_PY):
    if os.path.isdir(path) and path not in sys.path:
        sys.path.insert(0, path)

for module_name, label in (("vp_camera_driver", "VP camera driver"),
                           ("ue_bridge", "VP bridge")):
    try:
        __import__(module_name)
        print(f"{label} loaded")
    except Exception as exc:  # noqa: BLE001
        print(f"{label} failed: {exc}")

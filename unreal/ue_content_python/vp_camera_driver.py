# -*- coding: utf-8 -*-
"""Драйвер камеры внутри UE: приём углов, FOV, отметка времени применения.

Мост вызывает:
    import vp_camera_driver as d; result = d.set_angles(pan, tilt, roll)
"""
import time

import unreal

_CAMERA_LABEL = "VP_Camera"
RECORDER = None  # сюда рекордер ставит свой колбэк
_camera = None


def _find_camera():
    global _camera
    if _camera is not None:
        try:
            _camera.get_actor_location()
            return _camera
        except Exception:
            _camera = None
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        try:
            if actor.get_actor_label() == _CAMERA_LABEL:
                _camera = actor
                return actor
        except Exception:
            continue
    _camera = unreal.EditorLevelLibrary.spawn_actor_from_class(
        unreal.CineCameraActor, unreal.Vector(0, 0, 120))
    _camera.set_actor_label(_CAMERA_LABEL)
    return _camera


def set_fov(degrees: float) -> dict:
    """Горизонтальный угол обзора в градусах (через фокусное расстояние и filmback)."""
    cam = _find_camera()
    comp = cam.get_cine_camera_component()
    filmback = comp.get_editor_property("filmback")
    width_mm = float(filmback.get_editor_property("sensor_width"))
    focal = (width_mm / 2.0) / __import__("math").tan(__import__("math").radians(degrees) / 2.0)
    comp.set_editor_property("current_focal_length", focal)
    actual = __import__("math").degrees(2.0 * __import__("math").atan(width_mm / (2.0 * focal)))
    return {"fov_deg": round(actual, 2), "focal_mm": round(focal, 2), "sensor_mm": width_mm}


def set_angles(pan: float, tilt: float, roll: float, tag: int = 0) -> dict:
    """Применяет углы штатива (градусы) и возвращает метку времени применения."""
    cam = _find_camera()
    rot = unreal.Rotator(roll=-roll, pitch=tilt, yaw=-pan)
    cam.set_actor_rotation(rot, False)
    unreal.EditorLevelLibrary.set_level_viewport_camera_info(cam.get_actor_location(), rot)
    if RECORDER is not None:
        try:
            RECORDER(rot.yaw, rot.pitch, rot.roll)
        except Exception:
            pass
    return {"t": time.time(), "tag": tag,
            "yaw": round(rot.yaw, 2), "pitch": round(rot.pitch, 2), "roll": round(rot.roll, 2)}


def get_state() -> dict:
    cam = _find_camera()
    rot = cam.get_actor_rotation()
    loc = cam.get_actor_location()
    comp = cam.get_cine_camera_component()
    return {"yaw": round(rot.yaw, 2), "pitch": round(rot.pitch, 2), "roll": round(rot.roll, 2),
            "x": round(loc.x, 1), "y": round(loc.y, 1), "z": round(loc.z, 1),
            "focal_mm": round(float(comp.get_editor_property("current_focal_length")), 2),
            "label": cam.get_actor_label()}

# -*- coding: utf-8 -*-
"""Запись движения камеры в Level Sequence: ключи трансформа на possessable.

Через мост редактора:
    import vp_recorder as r; r.start("/Game/VPLab/VP_Take", 30)
    ... vp_camera_driver.set_angles(...) — ключи пишутся автоматически ...
    result = r.stop()
"""
from __future__ import annotations

import time

import unreal

_seq = None
_section = None
_rot = {}
_loc = {}
_start = 0.0
_fps = 30
_keys = 0
_recording = False


def _binding(seq):
    for binding in seq.get_bindings():
        try:
            if str(binding.get_display_name()) == "VP_Camera":
                return binding
        except Exception:
            continue
    return None


def start(seq_path: str = "/Game/VPLab/VP_Take", fps: int = 30) -> dict:
    global _seq, _section, _rot, _loc, _start, _fps, _keys, _recording
    if _recording:
        return {"ok": False, "reason": "уже пишем"}
    seq = unreal.EditorAssetLibrary.load_asset(seq_path)
    if seq is None:
        return {"ok": False, "reason": "секвенс не найден: " + seq_path}
    binding = _binding(seq)
    if binding is None:
        cams = [a for a in unreal.EditorLevelLibrary.get_all_level_actors()
                if a.get_actor_label() == "VP_Camera"]
        if not cams:
            return {"ok": False, "reason": "камера VP_Camera не найдена"}
        binding = seq.add_possessable(cams[0])

    track = None
    for item in binding.get_tracks():
        if item.get_class().get_name() == "MovieScene3DTransformTrack":
            track = item
            break
    if track is None:
        track = binding.add_track(unreal.MovieScene3DTransformTrack)
    sections = track.get_sections()
    section = sections[0] if sections else track.add_section()

    channels = section.get_all_channels()
    rot, loc = {}, {}
    for channel in channels:
        name = str(channel.get_name())
        if name.startswith("Rotation"):
            rot[name.split(".")[1][0]] = channel
        elif name.startswith("Location"):
            loc[name.split(".")[1][0]] = channel

    _seq, _section, _rot, _loc = seq, section, rot, loc
    _fps, _start, _keys, _recording = fps, time.time(), 0, True
    try:
        import vp_camera_driver as drv
        drv.RECORDER = add_current
    except Exception:
        pass
    return {"ok": True, "channels": len(channels), "rotation": sorted(rot),
            "has_location": bool(loc), "fps": fps}


def add_current(yaw: float, pitch: float, roll: float) -> int:
    global _keys
    if not _recording:
        return _keys
    try:
        frame = unreal.FrameNumber(int(round((time.time() - _start) * _fps)))
        # UE: Rotation.X = roll, Y = pitch, Z = yaw
        for axis, value in (("X", roll), ("Y", pitch), ("Z", yaw)):
            channel = _rot.get(axis)
            if channel is None:
                continue
            try:
                channel.add_key(frame, float(value))
            except Exception:
                pass
        _keys += 1
    except Exception:
        pass
    return _keys


def stop() -> dict:
    global _recording
    if not _recording:
        return {"ok": False, "reason": "запись не шла"}
    _recording = False
    try:
        import vp_camera_driver as drv
        drv.RECORDER = None
    except Exception:
        pass
    duration = round(time.time() - _start, 2)
    frames = max(1, int(round(duration * _fps)))
    try:
        _section.set_range(0, frames)
    except Exception:
        pass
    saved = False
    try:
        saved = bool(unreal.EditorAssetLibrary.save_asset(_seq.get_path_name()))
    except Exception:
        pass
    keys_in_curve = 0
    try:
        keys_in_curve = _rot["Z"].get_num_keys() if "Z" in _rot else 0
    except Exception:
        pass
    return {"ok": True, "keys": _keys, "frames": frames, "duration_s": duration,
            "keys_in_curve": keys_in_curve, "saved": saved,
            "sequence": _seq.get_name() if _seq else None}


def status() -> dict:
    return {"recording": _recording, "keys": _keys}

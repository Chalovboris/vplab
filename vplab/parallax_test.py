# -*- coding: utf-8 -*-
"""Сцена параллакса: маркеры глубины + два кадра с разным поворотом камеры.

Запуск через мост редактора (TCP 55557). Результат — два PNG в Saved/Screenshots.
"""
import asyncio
import json
import socket
import time

PORT = 55557
SHOTS = r"G:\Проект_доработки_штатива\UE_LiveLink\Saved\Screenshots"


def call(code: str, timeout: float = 60.0) -> dict:
    with socket.create_connection(("127.0.0.1", PORT), timeout=timeout) as sock:
        sock.sendall((json.dumps({"id": 1, "code": code}) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode("utf-8", errors="replace").splitlines()[0])


BUILD = r'''
import unreal

world = unreal.EditorLevelLibrary.get_editor_world()
# чистим прошлые маркеры
for a in unreal.EditorLevelLibrary.get_all_level_actors():
    if a.get_actor_label().startswith("Depth_"):
        unreal.EditorLevelLibrary.destroy_actor(a)

cube = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cube.Cube")
markers = [
    ("Depth_Near",   (400, 0, 60),    (1.2, 1.2, 1.2)),
    ("Depth_Mid",    (900, -160, 60), (1.0, 1.0, 1.0)),
    ("Depth_Far",    (1500, 240, 60), (0.8, 0.8, 0.8)),
    ("Depth_Left",   (700, -420, 60), (0.9, 0.9, 0.9)),
    ("Depth_Right",  (700, 420, 60),  (0.9, 0.9, 0.9)),
]
spawned = []
for label, loc, scale in markers:
    a = unreal.EditorLevelLibrary.spawn_actor_from_object(cube, unreal.Vector(*loc), unreal.Rotator(0,0,0))
    a.set_actor_label(label)
    a.set_actor_scale3d(unreal.Vector(*scale))
    spawned.append(label)

# камера
cams = [a for a in unreal.EditorLevelLibrary.get_all_level_actors() if a.get_actor_label() == "VP_Camera"]
if cams:
    cam = cams[0]
else:
    cam = unreal.EditorLevelLibrary.spawn_actor_from_class(unreal.CineCameraActor, unreal.Vector(0,0,120))
    cam.set_actor_label("VP_Camera")
cam.set_actor_location(unreal.Vector(0, 0, 120), False, False)
cam.set_actor_rotation(unreal.Rotator(roll=0, pitch=0, yaw=0), False)
result = {"markers": spawned, "camera": cam.get_name()}
'''


SET_VIEW = r'''
import unreal
cams = [a for a in unreal.EditorLevelLibrary.get_all_level_actors() if a.get_actor_label() == "VP_Camera"]
cam = cams[0]
loc = cam.get_actor_location()
rot = cam.get_actor_rotation()
unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)
result = {"loc": [round(loc.x,1), round(loc.y,1), round(loc.z,1)],
          "rot": [round(rot.pitch,2), round(rot.yaw,2), round(rot.roll,2)]}
'''


def set_rotation(yaw: float) -> str:
    return f'''
import unreal
cams = [a for a in unreal.EditorLevelLibrary.get_all_level_actors() if a.get_actor_label() == "VP_Camera"]
cam = cams[0]
cam.set_actor_rotation(unreal.Rotator(roll=0, pitch=0, yaw={yaw}), False)
loc = cam.get_actor_location(); rot = cam.get_actor_rotation()
unreal.EditorLevelLibrary.set_level_viewport_camera_info(loc, rot)
result = {{"yaw": round(rot.yaw,1)}}
'''


async def main() -> int:
    print("сборка сцены:", json.dumps(call(BUILD), ensure_ascii=False)[:300])
    for yaw in (0.0, 12.0):
        print("поворот:", json.dumps(call(set_rotation(yaw)), ensure_ascii=False)[:200])
        time.sleep(0.6)
        call(f'''
import unreal
unreal.SystemLibrary.execute_console_command(None, "HighResShot 1280x720")
result = "shot"
''')
        time.sleep(3.0)
    print("кадры:", SHOTS)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

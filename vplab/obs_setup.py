# -*- coding: utf-8 -*-
"""Настройка OBS для VPLab через obs-websocket v5.

Создаёт две сцены:
  A. «Живой»      — окно UE (фон) + Facecam с хромакеем поверх
  B. «Аватар»     — только окно UE (MetaHuman)

Запуск: python obs_setup.py
"""
import asyncio
import json

import websockets

URL = "ws://127.0.0.1:4455"
UE_WINDOW_HINT = "SCORP_LiveLink"
CAMERA_HINT = "Elgato"


class Obs:
    def __init__(self, ws):
        self.ws = ws
        self.counter = 0

    async def request(self, request_type: str, data: dict | None = None) -> dict:
        self.counter += 1
        payload = {"op": 6, "d": {"requestType": request_type,
                                  "requestId": str(self.counter),
                                  "requestData": data or {}}}
        await self.ws.send(json.dumps(payload))
        while True:
            raw = await asyncio.wait_for(self.ws.recv(), timeout=10)
            msg = json.loads(raw)
            if msg.get("op") == 7 and msg["d"].get("requestId") == str(self.counter):
                status = msg["d"].get("requestStatus", {})
                return {"ok": status.get("result", False),
                        "code": status.get("code"),
                        "comment": status.get("comment"),
                        "data": msg["d"].get("responseData", {})}


async def main() -> int:
    async with websockets.connect(URL, max_size=2 ** 22) as ws:
        hello = json.loads(await ws.recv())
        print("hello:", hello.get("d", {}).get("obsWebSocketVersion"))
        await ws.send(json.dumps({"op": 1, "d": {"rpcVersion": 1}}))
        identified = json.loads(await ws.recv())
        print("identified:", identified.get("op") == 2)
        obs = Obs(ws)

        version = await obs.request("GetVersion")
        print("OBS:", version["data"].get("obsVersion"))

        scenes = await obs.request("GetSceneList")
        print("сцены сейчас:", [s.get("sceneName") for s in scenes["data"].get("scenes", [])])

        # ---- окна и камеры ----
        windows = await obs.request("GetInputPropertiesListPropertyItems",
                                    {"inputName": "", "propertyName": "window"})
        # список окон доступен только у существующего источника, поэтому создаём временный
        print("создаю источники…")

        async def ensure_scene(name: str) -> None:
            r = await obs.request("CreateScene", {"sceneName": name})
            if not r["ok"] and r["code"] != 601:
                print(f"  scene {name}: {r['code']} {r['comment']}")

        async def ensure_input(scene: str, name: str, kind: str, settings: dict) -> None:
            r = await obs.request("CreateInput", {"sceneName": scene, "inputName": name,
                                                  "inputKind": kind, "inputSettings": settings,
                                                  "sceneItemEnabled": True})
            if not r["ok"]:
                print(f"  input {name}: {r['code']} {r['comment']}")

        # окно UE
        win_settings = {"method": "WGC", "capture_cursor": False, "client_area": False,
                        "window": f"{UE_WINDOW_HINT}:Unreal Editor"}
        # камера
        cam_settings = {"video_device_id": f"{CAMERA_HINT} Facecam Pro", "resolution": "1920x1080",
                        "fps": 60, "video_format": 0, "color_space": 0, "range": 0,
                        "buffering": False}

        await ensure_scene("A. Живой")
        await ensure_scene("B. Аватар")

        await ensure_input("B. Аватар", "UE (окно)", "window_capture", win_settings)
        await ensure_input("A. Живой", "UE (окно)", "window_capture", win_settings)
        await ensure_input("A. Живой", "Камера", "dshow_input", cam_settings)

        # порядок: камера сверху
        items = await obs.request("GetSceneItemList", {"sceneName": "A. Живой"})
        print("A источники:", [i.get("sourceName") for i in items["data"].get("sceneItems", [])])

        # хромакей на камеру
        chroma = await obs.request("CreateSourceFilter", {
            "sourceName": "Камера", "filterName": "Chroma Key",
            "filterKind": "chroma_key_filter_v2",
            "filterSettings": {"key_color_type": "green", "similarity": 400,
                               "smoothness": 80, "spill": 100}})
        print("chroma:", chroma["ok"], chroma["code"], chroma["comment"])

        # запись в mkv
        for cat, name, value in (("SimpleOutput", "RecFormat2", "mkv"),
                                 ("SimpleOutput", "RecQuality", "Stream"),
                                 ("SimpleOutput", "FilePath", r"G:\Проект_доработки_штатива\VPLab\recordings")):
            r = await obs.request("SetProfileParameter",
                                  {"parameterCategory": cat, "parameterName": name,
                                   "parameterValue": value})
            print(f"  set {cat}.{name}: {r['ok']} {r['code']}")

        # активная сцена A
        r = await obs.request("SetCurrentProgramScene", {"sceneName": "A. Живой"})
        print("set scene A:", r["ok"], r["code"])

        scenes = await obs.request("GetSceneList")
        print("итог, сцены:", [s.get("sceneName") for s in scenes["data"].get("scenes", [])])
        inputs = await obs.request("GetInputList")
        print("источники:", [(i.get("inputName"), i.get("inputKind")) for i in inputs["data"].get("inputs", [])])
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

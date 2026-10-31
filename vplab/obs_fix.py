# -*- coding: utf-8 -*-
"""Починка привязок OBS: окно UE и камера Elgato; возврат прежней сцены «Сцена»."""
import asyncio
import base64
import json

import websockets

URL = "ws://127.0.0.1:4455"
UE_WINDOW = "SCORP_LiveLink - Unreal Editor:UnrealWindow:UnrealEditor.exe"


class Obs:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0

    async def req(self, t, d=None):
        self.n += 1
        await self.ws.send(json.dumps({"op": 6, "d": {"requestType": t, "requestId": str(self.n),
                                                      "requestData": d or {}}}))
        while True:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), timeout=15))
            if m.get("op") == 7 and m["d"].get("requestId") == str(self.n):
                st = m["d"].get("requestStatus", {})
                return st.get("result", False), st.get("code"), st.get("comment"), m["d"].get("responseData", {})


async def main():
    async with websockets.connect(URL, max_size=2 ** 24) as ws:
        json.loads(await ws.recv())
        await ws.send(json.dumps({"op": 1, "d": {"rpcVersion": 1}}))
        json.loads(await ws.recv())
        o = Obs(ws)

        # камера: взять точный itemValue Elgato
        ok, _, _, data = await o.req("GetInputPropertiesListPropertyItems",
                                     {"inputName": "Камера", "propertyName": "video_device_id"})
        items = data.get("propertyItems", []) if data else []
        elgato = next((i["itemValue"] for i in items if "Elgato Facecam Pro" == i.get("itemName")), None)
        print("Elgato id:", elgato[:60] + "…" if elgato else None)

        if elgato:
            r = await o.req("SetInputSettings", {"inputName": "Камера",
                                                 "inputSettings": {"video_device_id": elgato,
                                                                   "resolution": "1920x1080",
                                                                   "fps": 60,
                                                                   "buffering": False},
                                                 "overlay": True})
            print("камера:", r[0], r[1], r[2])

        r = await o.req("SetInputSettings", {"inputName": "UE (окно)",
                                             "inputSettings": {"method": "WGC", "window": UE_WINDOW,
                                                               "capture_cursor": False,
                                                               "client_area": False},
                                             "overlay": True})
        print("окно UE:", r[0], r[1], r[2])

        # проверить снимком источника
        ok, code, com, data = await o.req("GetSourceScreenshot",
                                          {"sourceName": "UE (окно)", "imageFormat": "png",
                                           "imageWidth": 640})
        img = data.get("imageData", "") if data else ""
        if img.startswith("data:image"):
            raw = base64.b64decode(img.split(",", 1)[1])
            path = r"G:\Проект_доработки_штатива\VPLab\obs_ue_source.png"
            open(path, "wb").write(raw)
            print("снимок источника:", path, len(raw), "байт")
        else:
            print("снимок не получен:", ok, code, com)

        r = await o.req("SetCurrentProgramScene", {"sceneName": "Сцена"})
        print("прежняя сцена восстановлена:", r[0], r[1])
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

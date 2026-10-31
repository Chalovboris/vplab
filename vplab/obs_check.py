# -*- coding: utf-8 -*-
"""Проверка и починка привязок источников OBS (камера Elgato, окно UE)."""
import asyncio
import json

import websockets

URL = "ws://127.0.0.1:4455"


class Obs:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0

    async def req(self, t, d=None):
        self.n += 1
        await self.ws.send(json.dumps({"op": 6, "d": {"requestType": t, "requestId": str(self.n),
                                                      "requestData": d or {}}}))
        while True:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), timeout=10))
            if m.get("op") == 7 and m["d"].get("requestId") == str(self.n):
                st = m["d"].get("requestStatus", {})
                return st.get("result", False), st.get("code"), st.get("comment"), m["d"].get("responseData", {})


async def main():
    async with websockets.connect(URL, max_size=2 ** 22) as ws:
        json.loads(await ws.recv())
        await ws.send(json.dumps({"op": 1, "d": {"rpcVersion": 1}}))
        json.loads(await ws.recv())
        o = Obs(ws)

        ok, code, _, data = await o.req("GetSceneList")
        print("текущая сцена:", data.get("currentProgramSceneName"))

        # камеры (dshow) — список устройств
        for name in ("основная камера", "Камера", "Устройство захвата видео"):
            ok, code, com, data = await o.req("GetInputPropertiesListPropertyItems",
                                              {"inputName": name, "propertyName": "video_device_id"})
            items = data.get("propertyItems", []) if data else []
            elgato = [i for i in items if "lga" in str(i.get("itemName", "")).lower()
                      or "facecam" in str(i.get("itemName", "")).lower()]
            print(f"[{name}] ok={ok} устройств={len(items)} Elgato={elgato[:2]}")

        # окна для захвата
        ok, code, com, data = await o.req("GetInputPropertiesListPropertyItems",
                                          {"inputName": "UE (окно)", "propertyName": "window"})
        if data:
            wins = [i for i in data.get("propertyItems", []) if "unreal" in str(i).lower()
                    or "scorp" in str(i).lower()]
            print("окна UE:", wins[:3])
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

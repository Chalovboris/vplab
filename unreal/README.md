# UE 5.8 MCP: стенд виртуального продакшна

Проект: `SCORP_LiveLink.uproject` (движок 5.8.4, `N:\Epic Launcher\UE_5.8`).
Плагины включены: RemoteControl, PythonScriptPlugin, LiveLink, LiveLinkOpenTrackIO, LiveLinkFreeD, LiveLinkCamera.

## MCP-сервер

`mcp/unreal_mcp.py`, зарегистрирован в DSH как сервер **unreal** (12 инструментов).

Два бэкенда:

| Бэкенд | Что делает | Требования |
|---|---|---|
| **Headless** (`UnrealEditor-Cmd.exe -run=pythonscript`) | `ue_status`, `ue_python`, `ue_console`, `ue_list_actors`, `ue_spawn_actor`, `ue_livelink` | всегда работает, ~10 с на вызов |
| **Live** (Remote Control API, 127.0.0.1:30010) | `ue_ping`, `ue_describe`, `ue_get_property`, `ue_set_property`, `ue_call_function` | редактор запущен |

`ue_start_editor` поднимает редактор с проектом (в фоне, живёт независимо).

### Проверено

- `ue_status` → `engine 5.8.4`, проект, карта `Untitled`, 0 актёров, 9.9 с;
- `ue_python` → 159 классов LiveLink доступны, 8.9 с;
- `ue_list_actors` → 0 актёров, 9.5 с;
- `ue_livelink` → субъектов пока нет (источники не добавлены);
- `ue_ping` → 34 маршрута Remote Control API;
- `ue_start_editor` → редактор поднялся, порт 30010 слушается.

## Важное ограничение Remote Control

Вызов функций (`ue_call_function`) по умолчанию запрещён политикой:

```
Executing function 'KismetSystemLibrary ExecuteConsoleCommand' is not allowed by remote control settings
```

Включается в редакторе: **Project Settings → Plugins → Remote Control → Allow Any Remote Function Call**,
после чего кнопка подтверждения (security review). Чтение/запись свойств и `describe` работают без этого.

Альтернатива без ограничений — headless Python (уже работает) либо in-editor TCP-мост
(`mcp/ue_bridge.py`, запускается через `-ExecutePythonScript=...`, слушает 127.0.0.1:55557;
в текущей сессии редактор живёт недолго, поэтому мост не использовался как основной канал).

## Следующий шаг: телеметрия гимбала в UE

Кандидаты (по убыванию качества для virtual production):

1. **OpenTrackIO** (LiveLinkOpenTrackIO уже включён) — UDP multicast 239.135.1.0/24:55555,
   пакет `OTrk` + JSON (позиция, ориентация, линза, время). Ниже всего задержка, нативный плагин UE.
2. **FreeD** (LiveLinkFreeD) — простой бинарный протокол, поддержка в UE «из коробки», легко отлаживать.
3. **LiveLink Virtual Subject через Python** — гибко, но требует живого редактора и моста.
4. **OpenVR/SteamVR драйвер** — если нужен трекинг для VR-пайплайна.

План: мост `SCORP-Mini 2 → OpenTrackIO` (pan/tilt/roll → кватернион, время UE, частота 60–120 Гц),
затем actor с LiveLink-компонентом камеры и проверка задержки по хлопку.

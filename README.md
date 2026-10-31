<div align="center">
  <img src="docs/img/banner.png" alt="VPLab — гимбал как камера виртуальной студии" width="100%">
</div>

<p align="center">
  <img alt="Unreal Engine 5.8" src="https://img.shields.io/badge/Unreal_Engine-5.8-313131?logo=unrealengine&logoColor=white">
  <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%2F11-0078D4?logo=windows&logoColor=white">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="MIT" src="https://img.shields.io/badge/license-MIT-22D3EE">
  <a href="https://github.com/Chalovboris/vplab/releases"><img alt="Release" src="https://img.shields.io/badge/release-v1.1.0-F59E0B"></a>
</p>

<h3 align="center">FeiyuTech SCORP-Mini 2 → Windows → Unreal Engine 5.8 → OBS</h3>

<p align="center">
Потребительский гимбал управляет камерой виртуальной студии в реальном времени:<br>
живой эфир, запись движения в Sequencer и композитинг в OBS.
</p>

---

## Что это

**VPLab** — законченный конвейер виртуального продакшна из доступного железа. Физический
гимбал FeiyuTech SCORP-Mini 2 становится камерой Unreal Engine: его углы pan/tilt/roll
превращаются в движение `CineCameraActor`, сглаживаются и записываются в Level Sequence.
Никаких профессиональных трекеров и VP-камер — только гимбал, ПК и открытый код.

Проект вырос из практической задачи: вести лекции и записывать видео в объёмной 3D-студии,
где фон «живёт» и реагирует на движение камеры.

| | |
|---|---|
| 🎥 **Камера из гимбала** | Гимбал двигает CineCameraActor в UE; параллакс в 3D-сцене, а не статичная картинка. |
| ⚡ **60 Гц без дрожи** | BLE 10 Гц → One Euro-фильтр → UDP 60 Гц → пружина 0.18 с. Дрожание камеры σ 0.013°. |
| 🎬 **Запись в Sequencer** | Ключи трансформа пишутся в Level Sequence `VP_Take`: 520 ключей за 9 секунд. |
| 🪟 **Своё приложение** | PySide6-приложение с управлением гимбалом, вкладкой Unreal, монитором и установщиком. |
| 🧩 **OBS-композитинг** | Две сцены: живой ведущий на хромакее и MetaHuman-аватар. |
| 📚 **Документация** | 8 PDF-руководств, engineering summary и итоговый отчёт. |

## Архитектура

```mermaid
flowchart LR
    G["SCORP-Mini 2<br/>BLE · 10 Гц"] -->|углы| A["FeiyuGimbal.exe<br/>PySide6 · BLE"]
    A -->|"UDP 55600 · 60 Гц"| P["VPGimbalLink<br/>C++ · UE 5.8"]
    P --> C["VP_Camera<br/>CineCameraActor"]
    C --> V["Viewport / Sequencer"]
    A -.->|"TCP 55557"| B["In-editor bridge<br/>Python"]
    B --> R["vp_recorder<br/>VP_Take"]
    F["Facecam Pro"] --> O["OBS 33<br/>сцены A/B"]
    V --> O
    O --> S["Запись / стрим"]
```

- `yaw = −pan`, `pitch = tilt`, `roll = −roll`; FOV 90° считается из filmback камеры.
- Приложение владеет BLE-соединением (у гимбала только один клиент) и само отдаёт углы в UE.
- Внутри редактора Python-мост ставит задачи в игровой поток; Sequencer хранит ключи.

## Демонстрация

<img src="docs/img/scene.jpg" alt="Параллакс в рендере Unreal Engine: камера следует за гимбалом" width="100%">

*5 маркеров глубины: между yaw 0° и 12° меняется 65.4 % пикселей — ближние и дальние кубы
смещаются в разные стороны. Кадр из UE 5.8, камера `VP_Camera` следует за гимбалом.*

## Результаты

| Метрика | Значение |
|---|---|
| Частота команд | 56–61 Гц |
| Задержка телеметрия → UE | p50 78–81 мс в простое (до 225 мс при загруженном редакторе) |
| Дрожание камеры в покое | **σ 0.013°** при шуме входа ±0.08° |
| Отклик на ступеньку | 0.67 с до 0.4°, без перелёта |
| Запись в Sequencer | 520 ключей за 9 с при 60 fps |
| Кадр интерфейса приложения | 1.7–2.8 мс |
| Память приложения | ~98 МБ |

## Быстрый старт

### 1. Приложение

```powershell
python -m pip install PySide6 bleak
python app/run.py
```

Готовые `FeiyuGimbal.exe` и установщик — в [Releases](https://github.com/Chalovboris/vplab/releases).

### 2. Unreal Engine 5.8

1. Скопируйте `unreal/ue_content_python/*` в `<Project>/Content/Python/`.
2. Скопируйте `unreal/plugin/VPGimbalLink` в `<Project>/Plugins/`.
3. Скопируйте `unreal/mcp` в `<Project>/mcp/`.
4. Включите плагины `PythonScriptPlugin`, `RemoteControl`, `VPGimbalLink`.
5. Соберите C++-модуль — см. [СБОРКА_плагина_C++.pdf](docs/pdf/СБОРКА_плагина_C++.pdf).

При старте редактора `init_unreal.py` поднимает TCP-мост на `127.0.0.1:55557`.

### 3. Трансляция

```powershell
python <Project>/mcp/gimbal_ue_bridge.py --rate 60 --fov 90
```

Или в приложении: **Unreal → Проверить мост → Запустить трансляцию**. Статус и CSV-лог
пишутся в `%USERPROFILE%\VPLab\debug` (переопределяется `VPLAB_DEBUG_DIR`).

### 4. Запись

В приложении — **Начать запись** (пишет ключи в `VP_Take`), либо из моста редактора:

```python
import vp_recorder as r
r.start("/Game/VPLab/VP_Take", 30)
# ... движение камеры ...
result = r.stop()
```

## Структура репозитория

```
app/        Windows-приложение (PySide6, сборка, установщик, тесты)
unreal/     проект UE, C++-плагин VPGimbalLink, Python-мост и драйверы камеры
vplab/      live-панель отладки, стресс- и smooth-тесты, архитектурные заметки
docs/       PDF-руководства (RU), engineering summary (EN), итоговый отчёт (RU)
docs/img/   баннер и скриншоты для README
```

Бинарники (`FeiyuGimbal.exe`, установщик) публикуются в **GitHub Releases**, а не в git-истории.

## Документация

- [Архитектура платформы](docs/pdf/АРХИТЕКТУРА_платформы.pdf)
- [Плагин VPGimbalLink](docs/pdf/ПЛАГИН_VPGimbalLink.pdf)
- [Сборка C++-плагина](docs/pdf/СБОРКА_плагина_C++.pdf)
- [Запись в Sequencer](docs/pdf/ЗАПИСЬ_в_Sequencer.pdf)
- [Отладка моста](docs/pdf/ОТЛАДКА_моста.pdf)
- [План: хромакей и трансляция](docs/pdf/ПЛАН_хромакей_и_трансляция.pdf)
- [Установка на чистую машину](docs/pdf/УСТАНОВКА_чистая_машина.pdf)
- [Состояние системы](docs/pdf/СОСТОЯНИЕ_СИСТЕМЫ.pdf)
- [Engineering summary (EN)](docs/ENGINEERING_SUMMARY.md) · [ИТОГИ_работ.md](docs/ИТОГИ_работ.md)
- [Архитектурные заметки](vplab/АРХИТЕКТУРА.md) · [Заметки по отладке](vplab/ОТЛАДКА.md)

## Ограничения

- Гимбал принимает только одного BLE-клиента — приложение владеет соединением и отдаёт углы в UE.
- Телеметрия tilt квантована прошивкой до 1°; сглаживание и dead-band компенсируют ступеньки.
- Roll остаётся 0, пока не включён FPV-режим.
- C++-модуль нужно собирать из ASCII-пути: MSVC не читает кириллицу.
- Remote Control API требует «Allow Any Remote Function Call» для вызовов функций.
- Захват окна UE в OBS работает только при видимом (не свёрнутом) окне редактора.

## Перенос на другую машину

Пути по умолчанию рассчитаны на машину автора. На другой машине задайте переменные окружения
(все необязательные):

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `UE_PROJECT` | путь к `SCORP_LiveLink.uproject` | путь автора |
| `UE_ROOT` | каталог установки UE 5.8 | `N:\Epic Launcher\UE_5.8` |
| `VPLAB_DEBUG_DIR` | каталог `status.json` и CSV | `%USERPROFILE%\VPLab\debug` |
| `UE_BRIDGE_PORT` | порт in-editor моста | `55557` |

## Лицензия

[MIT](LICENSE) © 2026 VPLab contributors.

<details>
<summary>English summary</summary>

**VPLab** turns a consumer FeiyuTech SCORP-Mini 2 gimbal into a virtual-production camera for
Unreal Engine 5.8. A PySide6 Windows app owns the BLE link and streams angles over UDP; a C++
plugin (`VPGimbalLink`) receives them, applies cinematic critically-damped smoothing and drives a
CineCameraActor with viewport lock. Motion can be recorded into a Level Sequence through an
in-editor Python bridge, and OBS composites the UE render with a chroma-keyed presenter or a
MetaHuman scene. Measured: 56–61 Hz command rate, 78–81 ms p50 telemetry latency, σ 0.013° camera
jitter, 520 keys in 9 s. MIT licensed; binaries in Releases.

</details>

# VPLab — Engineering Summary

**Project:** FeiyuTech SCORP-Mini 2 → Windows control app → Unreal Engine 5.8 virtual production pipeline
**Period:** development log, 2026
**Scope note:** Android APK reverse-engineering (decompilation) is deliberately excluded from this summary.

---

## 1. Research phase

- Collected and verified the AK protocol used by the gimbal: frame layout
  (`A5 5A | src | dst | cmdId | msgId | len | payload | CRC16/XMODEM`), telemetry packet `0x1E`
  (17 bytes: tilt/roll/pan in 0.01°, task, motor strengths, peripherals, mode), command IDs for
  joystick, follow modes, user/system parameters, calibrations, AI module power, key events.
- Measured the device behaviour on real hardware: speed curve (pan saturates ≈13 °/s, tilt ≈21 °/s),
  mechanical limits (tilt −60…+137°, roll ±40°, pan unlimited), protection codes, drift
  (pan −0.026 °/min in LOCK, tilt/roll 0.000 °/min), BLE constraints (single client, 10 Hz telemetry).
- Produced the technical reference (`SCORP-Mini-2_техсправочник`, `…возможности_справочник`) with
  measured tables instead of marketing claims.

## 2. Windows application (the main deliverable)

- PySide6 desktop app reproducing the Android app functionality: device page, control page with
  joystick pad and attitude gauge, settings, log.
- "Liquid Glass" UI: backdrop blur, refraction lens effect rendered through `QGraphicsEffect`,
  cursor parallax, three palettes (graphite / porcelain / midnight), five accents, animated
  page transitions.
- Own icon set, PyInstaller one-file build, Inno Setup installer, desktop and Start-menu shortcuts.
- Performance work: debounced backdrop rebuild (19 ms → 0 ms on cache hit), parallax quantised to
  1 px, timer suspended when hidden; measured 1.7–2.8 ms per UI frame, ~98 MB RSS.

## 3. Unreal Engine integration

- **MCP server for UE 5.8** (12 tools) registered in the agent environment: headless Python backend
  (`UnrealEditor-Cmd -run=pythonscript`) plus live Remote Control API backend. Solved the RC
  "function calls not allowed" policy and the editor-lifecycle problem.
- **In-editor bridge** (TCP 55557): queues Python jobs onto the game thread via
  `register_slate_post_tick_callback` — the reliable way to drive the editor from outside.
- **Telemetry bridge** (`gimbal_ue_bridge.py`): BLE → angle stream → UE camera at 60 Hz, with
  One Euro filtering per axis, dead-band, optional latency prediction, latency/jitter statistics
  and CSV logging.
- **Camera control**: `VP_Camera` (CineCameraActor), FOV 90° computed from the camera filmback,
  yaw = −pan, pitch = tilt, roll = −roll; viewport locked to the camera.
- **Sequencer recording** (`vp_recorder.py`): transform keys written into Level Sequence
  `VP_Take`; verified 520 keys over 9 s of live motion at 60 fps.
- **UE plugin `VPGimbalLink`**: first a content-only Python plugin, then a compiled C++ module
  (UDP receiver, JSON parser, ticker, camera search via `UEditorActorSubsystem`, camera
  auto-spawn, FOV, viewport lock). Added cinematic smoothing: critically damped spring
  (`VP.SmoothTime` 0.18 s, `VP.MaxSpeed` 90 °/s), which reduced camera jitter to σ ≈ 0.013°
  with 0.67 s settle time and no overshoot.

## 4. Virtual production platform (two modes on one base)

- Mode A: live presenter — Facecam Pro → OBS chroma key → over UE background window.
- Mode B: MetaHuman avatar — UE renders character and set, camera driven by the gimbal.
- OBS 33.0.1 configured programmatically through obs-websocket: scenes "A. Живой" / "B. Аватар",
  Elgato source bound by device id, chroma key filter, MKV recording verified (26.8 MB / 6 s).
- Architecture, latency budget and chroma-key placement documented.

## 5. Application-level integration and tooling

- New "Unreal" menu page: bridge connection check, MCP/Remote Control check, telemetry start/stop,
  rate and FOV sliders, smoothing sliders (dead-band, pan, tilt) with hints and three presets,
  live monitor (rate, p50/p95 latency, jitter σ, applied angles), Sequencer record buttons.
- Single on/off orchestrator (`VPLab_OnOff.ps1`) plus desktop shortcuts: "VPLab — ВКЛ" starts UE,
  bridge and dashboard; "VPLab — ВЫКЛ" stops everything and frees ports.
- The app now forwards its own BLE telemetry straight to UE over UDP (port 55600), so a second
  BLE client is never needed — this removed the recurring "BLE busy" conflict.
- Debug dashboard (PySide6) with sparklines, status JSON and CSV log; stress and smoothness test
  scripts.

## 6. Measured results

| Metric | Value |
|---|---|
| Command rate | 56–61 Hz |
| Telemetry → UE latency | p50 78–81 ms idle (up to 225 ms when the editor is loaded) |
| Camera jitter at rest | σ 0.013° (input noise ±0.08°) |
| Step response | 0.67 s to 0.4°, no overshoot |
| Recording | 520 keys / 9 s |
| UI frame time | 1.7–2.8 ms |
| App memory | ~98 MB |

## 7. Documentation and release

- 9 Russian documents: architecture, chroma-key plan, plugin description, C++ build notes,
  Sequencer recording, bridge debugging, clean-machine install, system state.
- PDF set generated automatically from Markdown via a custom converter and LibreOffice Kit.
- Release folder: `FeiyuGimbal.exe`, `FeiyuGIMBAL-Setup-1.1.0.exe`, PDF set, plugin sources.

## 8. Known limitations

- Gimbal accepts only one BLE client (solved in app, still true for external tools).
- Tilt telemetry is quantised to 1° by firmware.
- Roll is 0 unless FPV mode is used.
- C++ module must be built from an ASCII path (MSVC cannot handle the Cyrillic project path).
- Remote Control API blocks function calls until "Allow Any Remote Function Call" is enabled.
- OBS window capture of the UE window was not verifiable in a headless session.

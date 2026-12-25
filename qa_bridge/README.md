[English](README.md) | [简体中文](README.zh-CN.md)

# N2R4A Unity QA Bridge (IL2CPP & Mono)

Lightweight loopback HTTP bridge injected into an isolated Unity QA copy (`unity_qa_dir`) via BepInEx so `n2r4a qa` and AI Agents can jump to any Naninovel script/line, inspect live actor/camera/variable state, and capture upright PNG screenshots.

## Endpoints (`http://127.0.0.1:19876`)
- `GET /health` — backend (`il2cpp`/`mono`), Naninovel initialization status, screen resolution, `timeScale`.
- `GET /goto?script=<Name>&line=<Index>` — hides title UI, clears previous scene/camera/FX, and jumps to the target Naninovel script & line.
- `GET /ctrl?action=pause|resume|step|continue|fast_on|fast_off` — playback control.
- `GET /state` — live player spot, camera offset/zoom/orthoSize, and all visible backgrounds & characters.
- `GET /uis` — list of managed Naninovel UIs and active state.
- `GET /vars` — dump of all Naninovel custom variables (`ICustomVariableManager`).
- `GET /run?code=<url_encoded_nani>` — execute ad-hoc Naninovel script text.
- `GET /shot` — capture upright backbuffer PNG inside `LateUpdate()` via `shared/FrameCapture.cs` (`RenderTexture.active = null`, with automatic active-camera render fallback if the backbuffer is transparent; keep the window visible to preserve screen-space overlay UI).

## Building

### IL2CPP (BepInEx 6 Unity.IL2CPP)
1. Install BepInEx 6 IL2CPP into `unity_qa_dir` and launch once so `BepInEx\interop\` is generated.
2. Build and deploy:
```powershell
dotnet build qa_bridge\il2cpp\N2R4A.QABridge.IL2CPP.csproj -c Release -p:UnityQaDir="<path-to-YourGame_QA>"
Copy-Item qa_bridge\il2cpp\bin\N2R4A.QABridge.IL2CPP.dll "<path-to-YourGame_QA>\BepInEx\plugins\"
```

### Mono (BepInEx 5 or BepInEx 6 Mono)
Supports both BepInEx 5 (`BepInEx.dll`) and BepInEx 6 Mono (`BepInEx.Unity.Mono` conditional namespace) plus `netstandard` Managed references.
1. Install BepInEx 5/6 Mono into `unity_qa_dir`.
2. Build and deploy:
```powershell
dotnet build qa_bridge\mono\N2R4A.QABridge.Mono.csproj -c Release -p:UnityQaDir="<path-to-YourGame_QA>" -p:UnityDataDir="<path-to-YourGame_QA>\YourGame_Data"
Copy-Item qa_bridge\mono\bin\N2R4A.QABridge.Mono.dll "<path-to-YourGame_QA>\BepInEx\plugins\"
```

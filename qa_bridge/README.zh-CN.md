[English](README.md) | [简体中文](README.zh-CN.md)

# N2R4A Unity QA Bridge（支持 IL2CPP 与 Mono）

通过 BepInEx 注入到独立隔离的 Unity 原版 QA 副本（`unity_qa_dir`）中的轻量级本地 HTTP 桥接插件，供 `n2r4a qa` 与 AI Agent 自由跳转 Naninovel 剧情行、读取实时立绘/相机/变量数值并抓取正立 PNG 截图。

## HTTP 接口（默认 `http://127.0.0.1:19876`）
- `GET /health`：后端类型（`il2cpp`/`mono`）、Naninovel 初始化状态、分辨率、`timeScale`。
- `GET /goto?script=<脚本名>&line=<行号>`：隐藏标题 UI、清理上一幕背景/立绘/相机/特效并跳转至指定脚本与行号。
- `GET /ctrl?action=pause|resume|step|continue|fast_on|fast_off`：播放控制与 15× 快进。
- `GET /state`：当前脚本播放位置、相机参数及全部可见背景与角色列表。
- `GET /uis`：列出所有受管 UI 及其可见性。
- `GET /vars`：导出全部 Naninovel 自定义变量（`ICustomVariableManager`）。
- `GET /run?code=<URL编码脚本>`：执行临时 Naninovel 脚本片段。
- `GET /shot`：在 `LateUpdate()` 中通过 `shared/FrameCapture.cs` 清空 `RenderTexture.active` 后抓取正立 PNG（若帧缓冲透明则自动回退到重绘活动相机；视觉比对时请保持窗口可见，避免回退模式遗漏屏幕空间 UI）。

## 编译与部署

### IL2CPP（BepInEx 6 Unity.IL2CPP）
1. 在 `unity_qa_dir` 中安装 BepInEx 6 IL2CPP 并先启动一次以生成 `BepInEx\interop\`。
2. 编译并部署：
```powershell
dotnet build qa_bridge\il2cpp\N2R4A.QABridge.IL2CPP.csproj -c Release -p:UnityQaDir="<path-to-YourGame_QA>"
Copy-Item qa_bridge\il2cpp\bin\N2R4A.QABridge.IL2CPP.dll "<path-to-YourGame_QA>\BepInEx\plugins\"
```

### Mono（BepInEx 5 或 BepInEx 6 Mono）
已兼容 BepInEx 5（`BepInEx.dll`）与 BepInEx 6 Mono（条件命名空间）及 `netstandard` Managed 引用。
1. 在 `unity_qa_dir` 中安装 BepInEx 5/6 Mono。
2. 编译并部署：
```powershell
dotnet build qa_bridge\mono\N2R4A.QABridge.Mono.csproj -c Release -p:UnityQaDir="<path-to-YourGame_QA>" -p:UnityDataDir="<path-to-YourGame_QA>\YourGame_Data"
Copy-Item qa_bridge\mono\bin\N2R4A.QABridge.Mono.dll "<path-to-YourGame_QA>\BepInEx\plugins\"
```

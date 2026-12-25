[English](known_pitfalls.md) | [简体中文](known_pitfalls.zh-CN.md)

# 常见坑位与实战经验清单

1. **Windows 下 `renpy.exe lint` 静默退出**：
   - 未将 `APPDATA` 重定向至工程内可写目录时，`renpy.exe` 可能在 `AppData\Roaming\RenPy\tokens\upgraded.txt` 触发 `PermissionError` 并以退出码 `0` 静默跳过校验。务必通过 `n2r4a lint` 执行。
2. **Unity QA Bridge 在 D3D11 下截屏倒置或黑屏**：
   - 若截屏时 `RenderTexture.active` 仍绑定着后处理缓冲，`CaptureScreenshotAsTexture()` 会截出上下颠倒或全黑的图。必须在 `LateUpdate()` 中先将 `RenderTexture.active = null` 再截屏（`finally` 中恢复）。
3. **IL2CPP 裁剪 `ScreenCapture.CaptureScreenshot(string)`**：
   - 写文件重载在 IL2CPP 构建中常被裁剪，统一使用 `CaptureScreenshotAsTexture()` + `ImageConversion.EncodeToPNG(tex)`。
4. **BepInEx 下 `HttpListener` 报「句柄无效」**：
   - 在 Unity IL2CPP 宿主中 `.NET 6` 的 `HttpListener` 易失败；改用标准 `TcpListener(IPAddress.Loopback, port)` 稳定可靠。
5. **Ren'Py GL2 自定义 Shader 预乘 Alpha**：
   - 输出颜色必须乘以 `u_nani_alpha`（`col *= u_nani_alpha`），否则淡入淡出时会出现灰白/黑边光晕。
6. **Naninovel 与 Ren'Py 变量大小写敏感性差异**：
   - Naninovel 自定义变量不区分大小写，而 Ren'Py 文本插值严格区分大小写（会直接抛 `NameError`）。务必通过 `n2r4a audit` 静态扫查。
7. **Ren'Py `Transform(function=...)` 序列化安全**：
   - 严禁传入局部闭包或 lambda，否则存档时报 `PicklingError`。必须定义为顶层类并给出类级默认属性。
8. **`n2r4a lint` 时 Ren'Py SDK 写入 `.rpyc` 权限问题**：
   - 即使 `script_lint_ok=true`，若 SDK 目录不可写导致 `.rpyc` 缓存写入失败，`n2r4a lint` 仍会返回 `clean=false` 与退出码 `1`。务必使用可写 SDK 副本并以 `clean` 字段为准。
9. **Unity `WaitingForInput` 时 `player.index` 偏移 1 位**：
   - Unity 等待输入时 `player.index` 指向**下一条**指令而非当前显示的对话；仅在确认上一条为 `PrintText` 时向 `n2r4a qa diff` 显式传 `--waiting-dialogue`。
10. **无头软件渲染会丢失背景染色**：
    - `N2R4A_HEADLESS=1` 仅适用于无窗口排查，软件渲染可能丢失背景 `TintMatrix` / 着色效果；正式视觉比对必须使用原生硬件渲染。
11. **隐藏 Unity 窗口时的相机回退可能缺失屏幕空间 UI**：
    - 当 `FrameCapture.cs` 检测到透明帧缓冲（常见于隐藏/最小化窗口）并回退到重绘活动相机时，屏幕空间覆盖 UI（如气泡/对话框）可能缺失；视觉比对时保持 Unity QA 窗口可见。
12. **`rpytest` 显式退出后的状态标记**：
    - 自动化 SDK 测试在采样后会显式退出以避免返回主菜单挂起，`rpytest` 可能将其标为 `not run`；`tests/run_sdk.py` 以进程退出码及 `N2_DONE` / `N2_OK` 标记为准。

[English](known_pitfalls.md) | [简体中文](known_pitfalls.zh-CN.md)

# Known Pitfalls & Hard-Won Lessons

1. **Windows `renpy.exe lint` silent exit**:
   - Without overriding `APPDATA` to a writable project-local folder, `renpy.exe` can hit `PermissionError` on `AppData\Roaming\RenPy\tokens\upgraded.txt` and exit with code `0` without running lint. `n2r4a lint` handles this automatically.
2. **D3D11 Y-flipped / black screenshots in Unity QA Bridge**:
   - Calling `CaptureScreenshotAsTexture()` while a post-processing `RenderTexture` is bound produces upside-down or black PNGs. Always execute inside `MonoBehaviour.LateUpdate()` and set `RenderTexture.active = null` beforehand (restoring `prevRt` in `finally`).
3. **IL2CPP stripped `ScreenCapture.CaptureScreenshot(string)`**:
   - File-path `CaptureScreenshot(string)` is often stripped in IL2CPP builds; use `CaptureScreenshotAsTexture()` + `ImageConversion.EncodeToPNG(tex)`.
4. **BepInEx `HttpListener` failure (`Handle is invalid`)**:
   - `.NET 6` `HttpListener` can fail inside Unity IL2CPP hosts on Windows. Use raw `System.Net.Sockets.TcpListener` bound to `127.0.0.1` instead.
5. **GL2 premultiplied alpha in custom Ren'Py shaders**:
   - Always multiply final RGB by `u_nani_alpha` (`col *= u_nani_alpha`) to prevent glowing white/dark halos during alpha fades.
6. **Naninovel vs. Ren'Py variable case sensitivity**:
   - Naninovel custom variables are case-insensitive (`{g_Playername}` == `{g_PlayerName}`); Ren'Py string interpolation (`[g_Playername]`) is strictly case-sensitive and raises `NameError` at runtime. Always run `n2r4a audit`.
7. **Ren'Py `Transform` pickle safety**:
   - Never pass closures/lambdas to `Transform(function=...)`; saving the game will raise `PicklingError`. Use top-level classes with class-level defaults.
8. **Ren'Py SDK `.rpyc` write permission during `n2r4a lint`**:
   - Even when `script_lint_ok` is `true`, if the Ren'Py SDK directory cannot write `.rpyc` caches, `n2r4a lint` returns `clean: false` and exit code `1`. Always run lint against a writable SDK copy and check `clean`, not only subprocess return codes.
9. **Unity `WaitingForInput` `player.index` offset**:
   - When Unity pauses at `WaitingForInput`, `player.index` points to the **next** command rather than the currently displayed dialogue. Pass `--waiting-dialogue` to `n2r4a qa diff` only after confirming the preceding command is `PrintText`.
10. **Headless software rendering drops background tinting**:
    - `N2R4A_HEADLESS=1` is useful for windowless diagnostics, but Ren'Py software rendering can omit background `TintMatrix` / shader coloring. Always use native hardware rendering for real visual diffing.
11. **Hidden Unity window camera fallback omits screen-space UI**:
    - When `FrameCapture.cs` detects a transparent backbuffer (common under hidden/minimized windows) and falls back to rendering active cameras directly, screen-space overlay UI (such as dialogue boxes/bubbles) may be absent. Keep the Unity QA window visible during visual QA.
12. **`rpytest` early-exit status reporting**:
    - Automated SDK tests exit explicitly after sampling to avoid hanging on return to main menu, so `rpytest` may label them `not run`. `tests/run_sdk.py` checks exit code + `N2_DONE` / `N2_OK` markers rather than `PASSED`.

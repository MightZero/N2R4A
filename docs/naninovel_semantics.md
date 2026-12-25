[English](naninovel_semantics.md) | [简体中文](naninovel_semantics.zh-CN.md)

# Naninovel Semantics Reference (for Ren'Py Porting)

## 1. Scene Coordinates (`ScenePosition`)
- Naninovel `ScenePosition = [x%, y%, z]`:
  - `x%`: `0` = left edge, `50` = screen center, `100` = right edge (`px = x / 100 * 1920`).
  - `y%`: `0` = bottom edge, `50` = center, `100` = top edge (`py = (100 - y) / 100 * 1080`).
  - `z`: Unity world depth; **smaller (more negative) `z` is closer to the camera** (higher Ren'Py `zorder`).
- Base backgrounds (`MainBackground`) default to `center` pivot `(0.5, 0.5)`:
  - `bg_ox = round((x - 50) / 100 * 1920)`
  - `bg_oy = round((50 - y) / 100 * 1080)`

## 2. Stateful Camera (`ModifyCamera`)
- Magnification: `M = 1.0 / max(0.05, 1.0 - zoom)`
- World-to-pixel: `1 world unit = 100 px` at `1920x1080` (`orthoSize = 5.4`).
- Ren'Py `master` layer transform:
  - `xoffset = -x * 100.0 * M`
  - `yoffset = +y * 100.0 * M`
- **Scale-aware bounds clamping**: `_nani_bg_bounds()` must multiply `half_w` and `half_h` by `MainBackground`'s active `scale` (`cover_zoom * params["Scale"]`). Ignoring background `Scale` causes false edge-clamping that shifts the entire `master` layer (both background and characters).

## 3. Layered Actor Expressions (`LayeredCharacter`)
- Expressions use comma-separated tokens applied in whitelist/incremental mode:
  - `Group>Layer`: Exclusive select (disable all sibling layers in `Group`, enable `Layer`).
  - `Group+Layer`: Additive enable.
  - `Group-Layer` or `Group-`: Disable specific layer or entire group.
  - Preset name (e.g., `formal`, `Lformal`): Expands via `comp_map` in `data/layers/<actor>.json`.
- **Deterministic tie-breaking**: When multiple layers share identical Unity sorting order / Z, resolve deterministically by semantic layer rank (`tail < body < underwear < pants/towel < outerwear < face < hand`).

## 4. 3D Euler Rotation (`Rotation`)
- Naninovel accepts 3D Euler `[rx, ry, rz]`. Under orthographic projection:
  - `scale_x *= cos(ry)`, `scale_y *= cos(rx)`, 2D roll = `-rz`.
  - If `abs(cos(rx)) < 0.01` or `abs(cos(ry)) < 0.01`, the actor is edge-on and must render with `alpha = 0.0`.

## 5. Text Printers & Rich Text
- Unity `TextMeshPro` tags (`<size=N>`, `<b>`) are often stripped during text extraction; the runtime printer recovers them from raw event `params["Text"]`.
- `ModifyTextPrinter` with `HideOther=true` (Naninovel default) fades out all other active bubble printers.

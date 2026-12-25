[English](naninovel_semantics.md) | [简体中文](naninovel_semantics.zh-CN.md)

# Naninovel 语义速查（Ren'Py 移植参考）

## 1. 场景坐标（`ScenePosition`）
- Naninovel `ScenePosition = [x%, y%, z]`：
  - `x%`：`0` 为左边缘、`50` 为水平居中、`100` 为右边缘（`px = x / 100 * 1920`）。
  - `y%`：`0` 为底边缘、`50` 为垂直居中、`100` 为顶边缘（`py = (100 - y) / 100 * 1080`）。
  - `z`：Unity 深度值；**`z` 越小（越负）越靠近镜头**，对应越高的 Ren'Py `zorder`。
- 主背景（`MainBackground`）默认居中锚点 `(0.5, 0.5)`：
  - `bg_ox = round((x - 50) / 100 * 1920)`
  - `bg_oy = round((50 - y) / 100 * 1080)`

## 2. 状态化相机（`ModifyCamera`）
- 放大倍率：`M = 1.0 / max(0.05, 1.0 - zoom)`
- 世界单位换算：`1920×1080`（`orthoSize = 5.4`）下 `1 world unit = 100 px`。
- Ren'Py `master` 图层偏移：
  - `xoffset = -x * 100.0 * M`
  - `yoffset = +y * 100.0 * M`
- **缩放感知的边界钳制**：`_nani_bg_bounds()` 必须将 `half_w` 与 `half_h` 乘以主背景当前的实际 `scale`（`cover_zoom * params["Scale"]`）。若漏乘 `scale`，偏移且放大的背景会触发误钳制，把整个 `master` 图层（含全部立绘）整体拉偏。

## 3. 分层立绘表达式（`LayeredCharacter`）
- 采用白名单 + 增量表达式（逗号分隔）：
  - `Group>Layer`：互斥切换（关闭 `Group` 内其他层，仅启用 `Layer`）。
  - `Group+Layer`：增量叠加启用。
  - `Group-Layer` 或 `Group-`：关闭指定层或整组。
  - 预设名（如 `formal`）：通过 `data/layers/<actor>.json` 中的 `comp_map` 展开。
- **确定性同层排序**：当多个图层在 Unity 中的排序值相同，按语义层级规则稳定排序（`tail < body < underwear < pants/towel < outerwear < face < hand`），防止身体盖住衣物。

## 4. 3D 欧拉旋转（`Rotation`）
- 正交投影下的 3D 欧拉角 `[rx, ry, rz]`：
  - `scale_x *= cos(ry)`、`scale_y *= cos(rx)`、2D 旋转角 = `-rz`。
  - 当 `abs(cos(rx)) < 0.01` 或 `abs(cos(ry)) < 0.01` 时图层侧身垂直于镜头，应设为 `alpha = 0.0`。

## 5. 文本打印机与富文本
- 原始脚本中的 `<size=N>`、`<b>` 标签在文本提取阶段可能被剥离，运行时打印机需从事件 `params["Text"]` 中还原字号与加粗。
- `ModifyTextPrinter` 默认 `HideOther=true`，切换打印机时淡出其余气泡。

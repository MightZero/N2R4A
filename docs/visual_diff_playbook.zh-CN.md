[English](visual_diff_playbook.md) | [简体中文](visual_diff_playbook.zh-CN.md)

# 视觉偏差诊断速查表

在 Phase 5（`n2r4a qa diff`）中，结合 `state_diff.json` 与 `side_by_side.png`，按本表快速定位根因。

## 1. 引擎缺陷（必须修复）

| 视觉 / 状态现象 | 常见根因 | 检查与修复位置 |
| :--- | :--- | :--- |
| 主背景有 `Scale > 1` 且带偏移时，全部立绘整体偏移数百像素 | `_nani_bg_bounds()` 未乘入主背景 `scale`，导致相机防露边对 `master` 层误钳制 | `nani_actor.rpy`（`stored_meta["scale"]`）与 `nani_camera.rpy`（`_nani_bg_bounds`） |
| 角色缺衣物、配件错位或躯干盖住服装 | `comp_map` 键名拼写不一致，或同深度图层排序不稳定 | `data/layers/<actor>.json` 与 `nani_actor.rpy`（`_layer_tie_rank`） |
| 角色绕 X/Y 轴旋转 90° 后仍可见 | 仅处理了 Z 轴平面旋转，忽略 3D 欧拉正交投影 | `nani_actor.rpy`（`_nani_extract_euler_2d`） |
| 超清 16:9 CG（`2500×1408` 等）被放大裁切 | 缺少到 `1920×1080` 的覆盖缩放归一化 | `nani_actor.rpy`（`_nani_bg_cover_zoom`） |
| 单角色模糊导致全屏模糊 | `Spawn Blur` 误作用到整个 `master` 层而非单角色 `Transform(blur=...)` | `nani_fx.rpy`（`nani_actor_blur`）与 `nani_actor.rpy`（`base_tr_kw`） |
| 切场景后残留反色、着色或混合模式 | Ren'Py `Transform` 粘滞属性未显式重置 | `_nani_handle_bg` / `_nani_handle_char` 最外层 `Transform` |
| 旧视频残留到新视频层 | 共用默认视频通道且隐藏时未停止播放 | `nani_actor.rpy` 独立通道 `nani_mov_0..7` |
| 从附加分支或特殊入口进入后气泡全部消失 | 该入口未挂载 `bubble_layer` | `nani_printer.rpy` 中自动检测并 `renpy.show_screen("bubble_layer")` |
| Q 版头像气泡纵向压扁 | 未按原图纵横比约束气泡高度 | `nani_printer.rpy`（`nani_compute_bubble_geom`） |
| 半透明背景/特效露出 Ren'Py 灰白棋盘格 | 覆盖层被误判为 `is_base_bg` 顶掉了底图 | `actor_rules.json`（区分 `base_bg_targets` 与覆盖层） |

## 2. 跨引擎固有差异（记录并放行）
- Unity TextMeshPro 与 Ren'Py FreeType 在子像素字距、换行点与描边粗细上的轻微差异。
- 随机粒子系统（飘雪、花瓣、光斑）的瞬时粒子坐标差异。
- 转场过渡中段（`Dissolve` / `RadialBlur` / `Ripple`）的微小时序差异。

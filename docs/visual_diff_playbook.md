[English](visual_diff_playbook.md) | [简体中文](visual_diff_playbook.zh-CN.md)

# Visual Diff Diagnostic Playbook

Use this table during Phase 5 (`n2r4a qa diff`) to diagnose discrepancies from `state_diff.json` + `side_by_side.png`.

## 1. Actionable Engine Defects (Must Fix)

| Visual / State Symptom | Primary Root Cause | Where to Inspect / Fix |
| :--- | :--- | :--- |
| All characters + background shifted by hundreds of pixels when `MainBackground` has `Scale > 1` + offset | `_nani_bg_bounds()` ignored `MainBackground`'s `scale`, causing false `master` layer clamping | `nani_actor.rpy` (`stored_meta["scale"]`) & `nani_camera.rpy` (`_nani_bg_bounds`) |
| Character outfit missing or body rendered over clothes | Missing/typo key in `comp_map` or unstable same-Z layer sort | `data/layers/<actor>.json` & `_layer_tie_rank` in `nani_actor.rpy` |
| Character still visible when rotated 90° on X/Y | 3D Euler rotation ignored; only Z roll applied | `_nani_extract_euler_2d` in `nani_actor.rpy` |
| High-res 16:9 CG (`2500x1408`, `2560x1440`) zoomed in / cropped | Missing cover/fit zoom normalization to `1920x1080` | `_nani_bg_cover_zoom` in `nani_actor.rpy` |
| Entire screen blurred when only one actor should blur | `Spawn Blur` applied to `master` instead of per-actor `Transform(blur=...)` | `nani_fx.rpy` (`nani_actor_blur`) & `nani_actor.rpy` (`base_tr_kw`) |
| Inverted colors or tint leaking into next scene | Sticky `Transform` properties (`matrixcolor`, `alpha`, `blend`, `rotate`) not explicitly reset | Outermost `Transform` in `_nani_handle_bg` / `_nani_handle_char` |
| Old video clip bleeding into a new video layer | Shared default movie channel not stopped or isolated | Dedicated channels `nani_mov_0..7` in `nani_actor.rpy` |
| Bubbles missing entirely after jumping to a bonus route / branch | `bubble_layer` screen not shown on that entry label | Auto-ensure `renpy.show_screen("bubble_layer")` in `nani_printer.rpy` |
| Avatar (`kind="q"`) bubble squashed vertically | Native aspect ratio not preserved against text box height | `nani_compute_bubble_geom` in `nani_printer.rpy` |
| Translucent CG / overlay shows Ren'Py checkerboard | Overlay mistakenly treated as `is_base_bg` replacing `bg` | `actor_rules.json` (`base_bg_targets` vs overlay) |

## 2. Inherent Cross-Engine Differences (Document & Accept)
- Sub-pixel font kerning, line-wrap breaks, or outline thickness between Unity TextMeshPro and Ren'Py FreeType.
- Exact particle positions in stochastic Unity ParticleSystems (snow, petals, sparkles).
- Minor easing curve / frame-timing differences during mid-transition frames (`Dissolve`, `RadialBlur`, `Ripple`).

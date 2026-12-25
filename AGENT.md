[English](AGENT.md) | [简体中文](AGENT.zh-CN.md)

# AGENT.md — N2R4A Autonomous Porting & Visual QA Handbook

> **Audience**: AI Agents porting Unity / Naninovel visual novels to Ren'Py using `n2r4a`.  
> **Core Strategy**: **Static Analysis → Representative Vertical Slice Alignment → Promotion Gate → Full-Scale Porting → Long-Tail Self-Healing → Human Final Sign-Off**.

---

## 0. Non-Negotiable Rules

1. **Never modify `unity_game_dir`**: The original Unity build is strictly read-only. All BepInEx injections must live inside an isolated `unity_qa_dir` copy.
2. **Never bake runtime visual effects into source images**: Scale, flip, alpha, invert, tint, blur, rotation, and blend modes must remain runtime-driven via Ren'Py `Transform` / GL2 shaders.
3. **Strict separation between core engine and game-specific adaptations**:
   - **General Naninovel semantics** (e.g. 3D Euler rotation, per-actor blur, scale-aware camera clamping) belong in `game/engine/nani_*.rpy`.
   - **Game-specific adaptations** (custom Unity UI prefabs, custom commands, multi-playthrough/achievement rules, special actor overrides) belong exclusively in `game/adapter/game_adapter.rpy` and `game/data/actor_rules.json`.
4. **Rollback & pickle safety**: Every `Transform(function=...)` callback must be a **top-level picklable class** with class-level default attributes — never a local closure or lambda. Verify save/load & rollback at both slice and full-scale checkpoints.
5. **Always verify via `n2r4a lint`**: On Windows, never invoke `renpy.exe lint` directly without isolating `APPDATA`; always run `n2r4a lint --config <project.json> --json`.
6. **Human-in-the-Loop Final Authority**: Agents autonomously execute porting, auditing, visual/state diffing, and defect repair, **but final visual verification and termination sign-off (deciding when visual fidelity is acceptable and which cross-engine differences to waive) MUST always remain with the human developer**.

---

## 1. Recommended Workflow (Vertical Slice First)

Do **not** blindly transpile all chapters on turn 1. Always stabilize the engine and configuration on a small, high-coverage vertical slice before scaling up.

### Phase 1 — Static Analysis & Engine Gap Discovery
```bash
n2r4a probe --config <project.json> --json
n2r4a audit --config <project.json> --gaps --json
```
- Identify `runtime_backend` (`il2cpp` or `mono`), `asset_source` (`addressables`, `resources`, or `addressables+resources`), `addressables_dir`, `unsupported_commands`, `custom_uis`, `spawn_fx`, and `transitions`.
- For pure `resources` builds (no Addressables TypeTrees), `n2r4a export` automatically extracts backgrounds/props/audio/unlockables/videos via `ResourceManager` (`globalgamemanagers` + `resources.assets`) and reports `resource_scripts_found` so you can extract scripts via `TypeTreeGenerator` or QA Bridge.
- **Select a Representative Vertical Slice** (1–2 feature-dense chapters — **do not** blindly pick Chapter 1 if it is narration-only). Pick chapters that jointly exercise layered characters, bubble printers, choices, camera zoom/pan, CGs, and FX.

### Phase 2 — Game-Specific Customization & Vertical Slice Porting
```bash
n2r4a init   --config <project.json> --json
n2r4a export --config <project.json> --all --json
n2r4a port   --config <project.json> --scripts <SliceScript1,SliceScript2> --json
```
- Note: `n2r4a export` supports granular category flags (`--scripts`, `--layers`, `--printers`, `--props`, `--bgs`, `--audio`, `--videos`, `--resources`, `--unlockables`) as well as `--all`. Always run `--scripts` (or `--all`) first so `data/scripts.json` label metadata is emitted alongside `data/events/*.json`.
- Customize `profile.json` / `actor_rules.json` / `game_adapter.rpy` (including optional `nani_custom_dialogue`) for the target game's quirks, and patch any missing generic Naninovel semantics in `engine/nani_*.rpy`.
- Deploy the matching QA Bridge (`qa_bridge/il2cpp` or `qa_bridge/mono`) into `unity_qa_dir/BepInEx/plugins/` and verify `n2r4a qa health --config <project.json>`.
- Run `n2r4a qa diff --script <S> --line <L> --event <E####> [--from-line <F>] [--waiting-dialogue]` on key frames of the vertical slice, inspecting `state_diff.json` first and `side_by_side.png` second (see [docs/visual_diff_playbook.md](docs/visual_diff_playbook.md)).

### Phase 3 — Slice Promotion Gate (Required Before Scaling Up)
Do **not** expand to full-scale porting until the vertical slice passes ALL of:
1. `n2r4a lint --config <project.json> --json` → `"clean": true` (using a writable Ren'Py SDK copy so `.rpyc` compilation succeeds; check `clean`, not just `script_lint_ok`).
2. Zero runtime `nani_warn` alerts during slice playthrough.
3. Zero structural visual/state defects (coordinate shifts, broken layers/outfits, wrong camera clamping, leaked tints/blurs) in slice `n2r4a qa diff`.
4. Automated save → mutate → rollback → reload roundtrip (`python -X utf8 tests/run_sdk.py roundtrip --config <project.json>`) passes with zero `PicklingError` and identical state snapshots.

### Phase 4 — Full-Scale Porting & Batch Long-Tail Cleanup
Once the slice gate passes, port the entire game in one pass:
```bash
n2r4a port  --config <project.json> --json
n2r4a audit --config <project.json> --json
n2r4a lint  --config <project.json> --json
```
Fix remaining long-tail issues **by category in batches** rather than ad-hoc chapter-by-chapter chasing:
1. **`undeclared_vars` & `case_mismatches`**: Declare `default` vars in `zz_chapter_defs.rpy`; fix case typos (Naninovel is case-insensitive; Ren'Py is case-sensitive).
2. **`unresolved_jumps`**: Wire entry/return labels (`Title`, `BonusRoute`, etc.) in `story/00_story_entries.rpy`.
3. **`UNIMPLEMENTED_UI` / `UNIMPLEMENTED_CMD`**: Inspect Unity prefabs (`RectTransform`, `Sprite`, `m_IsActive`, `PlayScript.scriptText`) and register handlers in `game_adapter.rpy`.
4. **`MISSING_LAYER` / `UNMAPPED_PRINTER`**: Fix `comp_map` keys or printer aliases.

### Phase 5 — Full-Project Automated Route Testing & High-Risk Visual Sampling
```bash
python -X utf8 tests/run_sdk.py route --config <project.json>
n2r4a qa sample --config <project.json> --count 15 --out qa_out/sample_plan.json
n2r4a qa diff   --config <project.json> --script <ScriptName> --line <LineIdx> --event <E####> --out qa_out/ --json
n2r4a qa report --config <project.json> --input qa_out/ --out qa_out/report.md --json
```
- Note: Use native hardware rendering for visual QA; `N2R4A_HEADLESS=1` is for windowless troubleshooting only (software rendering can drop background tinting). When Unity is waiting for input, `player.index` points to the next command — pass `--waiting-dialogue` only after confirming the preceding command is `PrintText`.
- Fix all **actionable engine defects** uncovered by sampling and re-verify via `n2r4a lint` + `n2r4a qa diff`.
- Stop iterating on **inherent cross-engine differences** (particle noise, TextMeshPro sub-pixel kerning, minor mid-transition timing) once documented — do not enter infinite micro-tuning loops.

### Phase 6 — Handoff for Human Final Visual Verification & Sign-Off
Present to the human developer:
- Full-route `audit` & `lint` results;
- `qa_out/report.md` with side-by-side comparisons and `state_diff.json` summaries;
- Explicit list of known non-aligned / cross-engine differences.
- **Wait for the human developer to perform final visual verification and decide whether to stop or request targeted follow-up fixes.**

---

## 2. On-Demand Reference Playbooks

Read these only when needed to keep context lean:
- Coordinates, camera formulas, layered actor expressions → [docs/naninovel_semantics.md](docs/naninovel_semantics.md)
- Visual symptom → root cause → fix lookup table → [docs/visual_diff_playbook.md](docs/visual_diff_playbook.md)
- Windows / Ren'Py / Unity / IL2CPP / Mono pitfalls → [docs/known_pitfalls.md](docs/known_pitfalls.md)

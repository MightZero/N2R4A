[English](AGENT.md) | [简体中文](AGENT.zh-CN.md)

# AGENT.md — N2R4A 自主移植与视觉分析总控手册

> **对象**：使用 `n2r4a` 将 Unity / Naninovel 视觉小说移植至 Ren'Py 的 AI Agent。  
> **核心策略**：**静态分析 → 代表性小样本（垂直切片）特异化适配与对齐 → 切片准出门禁 → 规模化全量移植 → 长尾异常批量自愈 → 人类开发者最终视觉验证与终止判断**。

---

## 0. 铁律（Non-Negotiables）

1. **绝不修改 `unity_game_dir`**：原版游戏目录始终只读；任何 BepInEx 注入必须在独立的 `unity_qa_dir` 副本中进行。
2. **绝不离线破坏原始图片**：缩放、翻转、透明度、反色、着色、模糊、旋转、混合模式一律由运行时 `Transform` / GL2 Shader 驱动。
3. **通用内核与游戏特例严格分层**：
   - **Naninovel 通用语义补全**（如 3D 欧拉旋转、单角色模糊、背景缩放感知相机钳制）写入 `game/engine/nani_*.rpy`；
   - **目标游戏特异化适配**（自定义 Unity UI 预制体、专属指令、成就/多周目逻辑、特殊角色叠层规则）一律写入 `game/adapter/game_adapter.rpy` 与 `game/data/actor_rules.json`。
4. **序列化与回滚安全**：所有 `Transform(function=...)` 回调必须是**顶层可序列化（picklable）类**且带类级默认属性，禁止闭包或 lambda；切片与全量阶段均需验证存档/回滚安全。
5. **每次改完代码必跑 `n2r4a lint`**：Windows 下严禁裸调 `renpy.exe lint`（未隔离 `APPDATA` 会静默跳过）；一律通过 `n2r4a lint --config <project.json> --json` 校验。
6. **人类拥有最终视觉验收与终止决定权**：Agent 自主执行移植、审计、双端视觉/状态比对与缺陷修复，但**最终视觉验证以及何时终止调优（哪些跨引擎差异可放行）必须由人类开发者决定**，Agent 不得擅自宣布最终视觉验收通过。

---

## 1. 推荐标准流程（垂直切片先导法）

**切忌一上来就盲目全量转译所有章节**。必须先通过小样本打透引擎与配置，再规模化扩量。

### Phase 1：静态分析与特性缺口摸底
```bash
n2r4a probe --config <project.json> --json
n2r4a audit --config <project.json> --gaps --json
```
- 识别 `runtime_backend`（`il2cpp` 或 `mono`）、`asset_source`（`addressables` / `resources` / `addressables+resources`）、`addressables_dir`、`unsupported_commands`、`custom_uis`、`spawn_fx` 与 `transitions`。
- 对纯 `resources` 构建（无 Addressables TypeTree），`n2r4a export` 会自动通过 `ResourceManager`（`globalgamemanagers` + `resources.assets`）导出背景/道具/音频/解锁项/视频，并报告 `resource_scripts_found` 提示改用 `TypeTreeGenerator` 或 QA Bridge 导出脚本。
- **挑选代表性小样本（垂直切片）**：不要盲选第 1 章（很多序章只有纯旁白）；应根据静态分析选择 **1–2 个特性密度最高的章节**（同时覆盖分层立绘、气泡打印机、选项分支、相机移动/缩放、CG 与特效）。

### Phase 2：特异化引擎/配置适配与小样本对齐
```bash
n2r4a init   --config <project.json> --json
n2r4a export --config <project.json> --all --json
n2r4a port   --config <project.json> --scripts <SliceScript1,SliceScript2> --json
```
- 注：`n2r4a export` 支持按类别细粒度导出（`--scripts`, `--layers`, `--printers`, `--props`, `--bgs`, `--audio`, `--videos`, `--resources`, `--unlockables`）或 `--all`。务必先跑 `--scripts`（或 `--all`）以生成 `data/scripts.json` 标签位索引与 `data/events/*.json`。
- 针对目标游戏特性配置 `profile.json` / `actor_rules.json` / `game_adapter.rpy`（含可选的 `nani_custom_dialogue`），并在 `engine/nani_*.rpy` 中补齐通用 Naninovel 语义。
- 按后端类型编译部署 `qa_bridge/il2cpp` 或 `qa_bridge/mono` 至 `unity_qa_dir/BepInEx/plugins/`，调用 `n2r4a qa health` 确认就绪。
- 对小样本关键帧运行 `n2r4a qa diff --script <S> --line <L> --event <E####> [--from-line <F>] [--waiting-dialogue]`，**先看 `state_diff.json`，再看 `side_by_side.png`**，对照 [docs/visual_diff_playbook.zh-CN.md](docs/visual_diff_playbook.zh-CN.md) 持续修复至小样本无错且较好对齐。

### Phase 3：切片准出门禁（扩量前必检）
小样本必须全部满足以下条件，才能进入全量移植：
1. `n2r4a lint --config <project.json> --json` 返回 `"clean": true`（需使用具备写权限的 Ren'Py SDK 副本以确保 `.rpyc` 编译成功；以 `clean` 而非仅 `script_lint_ok` 为准）。
2. 小样本流程运行期间无 `nani_warn` 运行时告警。
3. 小样本 `n2r4a qa diff` 无结构性缺陷（无整体坐标偏移、无缺衣/层级倒置、无相机误钳制、无反色/模糊泄漏）。
4. 自动化存档 → 修改状态 → 回滚 → 读档验证（`python -X utf8 tests/run_sdk.py roundtrip --config <project.json>`）通过，无 `PicklingError` 且快照一致。

### Phase 4：规模化全量移植与长尾异常批量清扫
通过门禁后，一次性全量转译所有章节：
```bash
n2r4a port  --config <project.json> --json
n2r4a audit --config <project.json> --json
n2r4a lint  --config <project.json> --json
```
对剩余长尾异常采用**按类型批量归类修复**，而非逐章盲测：
1. **`undeclared_vars` 与 `case_mismatches`**：在 `zz_chapter_defs.rpy` 补全 `default` 声明，修正大小写拼写（Naninovel 不区分大小写，Ren'Py 区分）。
2. **`unresolved_jumps`**：在 `story/00_story_entries.rpy` 补齐入口/回跳标签（如 `Title`、`BonusRoute`）。
3. **`UNIMPLEMENTED_UI` / `UNIMPLEMENTED_CMD`**：解析 Unity 预制体（`RectTransform`、`Sprite`、`m_IsActive`、`PlayScript.scriptText`）并在 `game_adapter.rpy` 注册复刻实现。
4. **`MISSING_LAYER` / `UNMAPPED_PRINTER`**：修复分层 `comp_map` 键名或打印机别名映射。

### Phase 5：全作自动化路线测试与高风险帧视觉抽样
```bash
python -X utf8 tests/run_sdk.py route --config <project.json>
n2r4a qa sample --config <project.json> --count 15 --out qa_out/sample_plan.json
n2r4a qa diff   --config <project.json> --script <ScriptName> --line <LineIdx> --event <E####> --out qa_out/ --json
n2r4a qa report --config <project.json> --input qa_out/ --out qa_out/report.md --json
```
- 注：视觉比对必须使用原生硬件渲染；`N2R4A_HEADLESS=1` 仅用于无窗口排查（软件渲染会丢失部分背景染色）。Unity 等待输入时 `player.index` 指向下一条指令，仅在确认上一条为 `PrintText` 时显式加 `--waiting-dialogue`。
- 修复抽样暴露的全部**引擎缺陷**，每次修复后复跑 `n2r4a lint` 与同点位 `n2r4a qa diff`。
- 对**跨引擎固有差异**（随机粒子位置、TextMeshPro 子像素字距、转场中段微小时序）做好记录后停止微调，避免陷入死循环。

### Phase 6：移交人类开发者进行最终视觉验证与终止判断
向人类开发者提交：
- 全路线 `audit` 与 `lint` 结果；
- `qa_out/report.md`（含并排对比图与 `state_diff.json` 汇总）；
- 明确的「已知跨引擎固有差异 / 非完全对齐清单」。
- **由人类开发者完成最终视觉验证，并决定是否终止移植或提出定点精修要求。**

---

## 2. 按需查阅专题手册

为节省上下文，仅在遇到对应问题时查阅：
- 坐标换算、相机公式、分层立绘表达式 → [docs/naninovel_semantics.zh-CN.md](docs/naninovel_semantics.zh-CN.md)
- 视觉偏差现象 → 根因 → 修复代码定位速查 → [docs/visual_diff_playbook.zh-CN.md](docs/visual_diff_playbook.zh-CN.md)
- Windows / Ren'Py / Unity / IL2CPP / Mono 避坑清单 → [docs/known_pitfalls.zh-CN.md](docs/known_pitfalls.zh-CN.md)

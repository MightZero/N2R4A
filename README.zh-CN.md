[English](README.md) | [简体中文](README.zh-CN.md)

# N2R4A — Naninovel to Renpy for Agent Toolkit

> [通用配置模板](project.example.json) · [示例 Profile 占位模板](profiles/example/profile.json)

旧版 `ResourceManager` 字段解析由 `n2r4a export` 自动启用。统一使用 `init`、`export --all`、`port`、`audit`、`lint`。`audit --strict` 在有警告时也会返回失败。检查 `coverage` 和 `clean` 后再评估实际功能。

独立测试副本可运行 `python tests/regression.py <配置路径>`。默认每个项目只跑首项，完整回归显式增加 `--full`。测试会写存档。

**N2R4A**（*Naninovel to Renpy for Agent Toolkit*）是一套面向 **AI Agent 自主协作** 设计的通用 **Unity / Naninovel → Ren'Py** 视觉小说移植工具链。

它将经过实战验证的「事件驱动 Ren'Py 兼容引擎 + 全量 Unity 资产与脚本提取管线 + 全局控制流转译器 + 静态审计与自动化 SDK 路线/存档回滚测试 + 双运行时（IL2CPP / Mono）BepInEx 视觉 QA 闭环」从具体游戏彻底剥离，提供统一的 `n2r4a` CLI、结构化 JSON 报告与 Agent 自主工作流规范（[AGENT.zh-CN.md](AGENT.zh-CN.md)）。

> [!IMPORTANT]
> **框架定位与开源贡献说明**
>
> 本项目**仅提供框架、架构设计与移植思路参考**。在实际移植具体游戏时，通常需要 AI Agent（或开发者）针对目标 Unity/Naninovel 版本的特性，**对引擎功能、适配器乃至 N2R4A 本体进行特异性修改**；同时也非常欢迎开源社区提交 PR，将可复用的改进**通用化并贡献回 N2R4A**。

> [!CAUTION]
> **版权与免责声明**
>
> 在使用本项目移植任何作品前，**请务必确认你拥有对应作品的版权，或已取得版权方的明确许可**。本项目作者**不对任何由使用本项目所引发的版权问题、侵权索赔或法律纠纷承担任何责任**。

> [!WARNING]
> **安全提示**：仅在可信的游戏构建与配置文件上运行 N2R4A。Naninovel 脚本表达式与 profile 补丁会被转译为可执行的 Ren'Py / Python 代码。

## 核心特性

- **Agent-First 设计**：所有 `n2r4a` 子命令均支持 `--json` 结构化输出与确定性退出码；[AGENT.zh-CN.md](AGENT.zh-CN.md) 定义 6 阶段垂直切片先导 SOP、运行时告警处置协议与视觉偏差诊断手册。
- **双源提取管线（`n2r4a export`）**：同时支持 **Addressables** 与纯 **`ResourceManager`（`globalgamemanagers` / `data.unity3d` + `resources.assets`）** 构建，导出脚本与标签元数据（`data/scripts.json` + `data/events/*.json`）、分层角色（`data/layers/*.json`）、打印机预制体（`data/printer_manifest.json`）、背景、道具、音频、视频与解锁资源。
- **全局图转译器（`n2r4a port`）**：先构建跨脚本全局控制流图再按需筛选输出 `pk_*.rpy`，支持小样本定向转译（`--scripts`）、菜单分组、条件选项、`Gosub`/`Return`、父路由标签与受约束的配置补丁。
- **零耦合运行时内核（`runtime/game/`）**：8 个通用引擎模块（`engine/nani_*.rpy`）+ 开箱可用的功能型界面模板（`nani_screens.rpy`，宿主已有 `screens.rpy` 时自动保留）+ `adapter/game_adapter.rpy` 扩展钩子（`nani_register_ui_handler`、`nani_register_custom_cmd`、`nani_custom_dialogue`）。
- **游戏 Profile 体系（`profiles/`）**：将单游戏的入口、变量初值、别名、角色比例与自定义适配器隔离在源码 profile 目录中，不进入通用 wheel 安装包。
- **自动化验证套件（`tests/`）**：内置 35+ 项单元与参考回归测试、自动化从 `start` 到结局的 SDK 选路测试（`tests/run_sdk.py route`）与真实存档 → 修改 → 回滚 → 读档快照比对测试（`tests/run_sdk.py roundtrip`）。
- **双运行时 Unity QA Bridge（`qa_bridge/`）**：基于共享反射核心（`FrameCapture.cs` + `HttpServer.cs` + `NaninovelBridge.cs`）同时支持 **IL2CPP（BepInEx 6, `.NET 6`）** 与 **Mono（BepInEx 5/6, `.NET 4.7.2`）**。

## 目录结构

```text
N2R4A/
├── AGENT.md                      # AI Agent 自主移植与视觉分析总控手册（英文，默认）
├── AGENT.zh-CN.md                # AI Agent 总控手册（简体中文）
├── README.md                     # 项目说明（英文，默认）
├── README.zh-CN.md               # 项目说明（简体中文）
├── pyproject.toml                # Python 包配置（wheel 仅含 CLI 与通用运行时）
├── project.example.json          # 新游戏通用配置模板
├── n2r4a/                        # Python CLI 与核心工具链包
│   ├── cli.py                    # 统一入口：init / probe / export / port / audit / lint / qa
│   ├── config.py                 # project.json 与 profile 加载器（相对路径以配置文件目录为准）
│   ├── probe/                    # Unity/Naninovel 探测（IL2CPP/Mono、Addressables、bundle）
│   ├── exporters/                # events / layers / printers / unity_assets / videos / resources（双源导出）
│   ├── transpiler/               # 全局图编译器、流程/指令发射器与 portkit
│   ├── audit/                    # 递归静态审计、特性缺口扫描、隔离 APPDATA 的 Ren'Py lint
│   └── qa/                       # QA Bridge 客户端、SDK 事件回放抓取、高风险采样与双端 Diff
├── runtime/                      # 通用 Ren'Py 运行时模板（通过 n2r4a init 同步）
│   └── game/
│       ├── engine/               # 8 个零耦合核心引擎模块
│       ├── adapter/              # 游戏专属扩展钩子模板
│       ├── data/actor_rules.json # 可配置运行时规则与默认值
│       ├── nani_screens.rpy      # 功能型默认界面模板（宿主已有 screens.rpy 时不覆盖）
│       └── debug_bridge.rpy      # Ren'Py 实时状态导出与 QA 桥接
├── profiles/                     # 仅提供示例占位模板（不分发任何特定游戏适配器）
├── qa_bridge/                    # Unity BepInEx 注入插件源码（shared + il2cpp + mono）
├── tests/                        # 单元测试、参考对照器、SDK 自动选路与存读档回滚运行器
└── docs/                         # 专题速查手册（中英双语，按需加载）
    ├── naninovel_semantics.md
    ├── visual_diff_playbook.md
    └── known_pitfalls.md
```

## 快速开始

```bash
# 1. 安装 N2R4A CLI（完整导出需额外安装 UnityPy、Pillow、ffmpeg 与 ffprobe）
pip install -e ".[unity]"

# 2. 复制 project.example.json，填写相对路径与 export.entry_script 后初始化并探测
n2r4a init  --config path/to/project.json --json
n2r4a probe --config path/to/project.json --json

# 3. 导出事件表与资产（仅导事件用 --scripts，全量导出用 --all）
n2r4a export --config path/to/project.json --all --json

# 4. 垂直切片先导：仅转译 1~2 个高覆盖率代表章节 -> 审计与 Lint -> 双端对齐
n2r4a port  --config path/to/project.json --scripts Chapter1,Chapter2 --json
n2r4a audit --config path/to/project.json --json
n2r4a lint  --config path/to/project.json --json

# 5. 小样本通过准出门禁后，扩大到全量移植并批量清扫长尾异常
n2r4a port  --config path/to/project.json --json
n2r4a audit --config path/to/project.json --gaps --json
n2r4a audit --config path/to/project.json --json
n2r4a lint  --config path/to/project.json --json

# 6. 自动化测试验证（单元测试、存读档回滚与连续选路）
python -m unittest discover -s tests
python -X utf8 tests/run_sdk.py roundtrip --config path/to/project.json
python -X utf8 tests/run_sdk.py route     --config path/to/project.json

# 7. 双端视觉与状态比对 QA（加 --event E0012 通过 Ren'Py SDK 自动回放对应事件）
n2r4a qa sample --config path/to/project.json --count 15 --json
n2r4a qa diff   --config path/to/project.json --script Chapter1 --line 120 --event E0078 --waiting-dialogue --out qa_out --json
n2r4a qa report --config path/to/project.json --input qa_out --out qa_out/report.md --json
```

## 推荐移植流程与人类最终验收

N2R4A 推荐采用**垂直切片先导（Vertical Slice First）**工作流（详见 [AGENT.zh-CN.md](AGENT.zh-CN.md)）：
1. **静态分析**：探测原版后端（IL2CPP/Mono）、资产结构与指令/UI/转场缺口。
2. **代表性小样本对齐**：挑选 1–2 个特性密度最高的章节，针对目标游戏特异化定制 `profile.json` / `actor_rules.json` / `game_adapter.rpy`（及通用引擎缺口补全），通过 `n2r4a lint` 与 `n2r4a qa diff` 将小样本打磨至无错且较好对齐。
3. **切片准出门禁**：小样本满足 `lint` 通过（`clean: true`）、0 运行时告警、无结构性视觉偏差且存读档回滚验证通过后，再扩大规模。
4. **全量移植与长尾自愈**：全量转译剩余章节，由 Agent 按错误类型批量清扫长尾静态/运行时异常、跑通自动化路线测试并抽样复核高风险帧。
5. **人类最终视觉验证与终止判断**：N2R4A 致力于**全流程可玩 + 高还原度演出对齐**，但不保证与 Unity 原版 100% 逐像素视觉一致（粒子、特定后处理与 TextMeshPro 排版采用等效实现）。**最终视觉验证以及何时终止调优、放行哪些跨引擎差异，始终应由人类开发者决定。**

## 许可证

本项目采用 [MIT 许可证](LICENSE) 开源 — Copyright (c) 2026 MightZero。该许可证仅涵盖 N2R4A 工具链源码本身，不包含任何第三方游戏资源或剧本。

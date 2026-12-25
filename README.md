[English](README.md) | [简体中文](README.zh-CN.md)

# N2R4A — Naninovel to Renpy for Agent Toolkit

> [Generic Config Template](project.example.json) · [Example Profile Placeholder](profiles/example/profile.json)

**N2R4A** (*Naninovel to Renpy for Agent Toolkit*) is a general-purpose, **Agent-first** toolchain for porting **Unity / Naninovel** visual novels to **Ren'Py**.

It decouples a battle-tested architecture — an event-driven Naninovel-compatible Ren'Py runtime, full Unity asset & script extraction pipelines, global-graph transpilation, full-route static & automated SDK route/save testing, and a dual-runtime (IL2CPP + Mono) BepInEx visual QA loop — from any specific game, exposing a unified `n2r4a` CLI with machine-readable JSON reports and a structured autonomous workflow handbook ([AGENT.md](AGENT.md)).

> [!IMPORTANT]
> **Scope & Framework Notice**
>
> This project is provided **solely as a framework, reference architecture, and starting methodology**. Real-world porting generally requires your AI Agent (or developer) to make **game-specific modifications to the runtime engine, adapters, and even N2R4A itself** to fit the target Unity/Naninovel build. Contributions to the open-source community that **generalize** N2R4A for broader Naninovel versions and patterns are warmly welcomed.

> [!CAUTION]
> **Copyright & Legal Notice**
>
> Before using this project to port any work, **ensure that you own the copyright to that work or have obtained explicit permission from the copyright holder**. The author(s) of N2R4A assume **no responsibility or liability** for any copyright infringement, intellectual property claims, or legal disputes arising from the use of this project.

> [!WARNING]
> **Security Note**: Only run N2R4A on trusted game builds and configuration profiles. Naninovel script expressions and profile patches are transpiled into executable Ren'Py / Python code.

## Key Features

- **Agent-First Design**: Every `n2r4a` subcommand supports `--json` structured output and deterministic exit codes. [AGENT.md](AGENT.md) defines a 6-phase Vertical-Slice-First SOP, warning triage protocols, and a visual-diff playbook.
- **Dual-Source Extraction Pipeline (`n2r4a export`)**: Supports both **Addressables** builds and pure **`ResourceManager` (`globalgamemanagers` / `data.unity3d` + `resources.assets`)** builds, extracting scripts & label metadata (`data/scripts.json` + `data/events/*.json`), layered character rigs (`data/layers/*.json`), text printers (`data/printer_manifest.json`), backgrounds, props, audio, videos, and unlockables.
- **Global-Graph Transpiler (`n2r4a port`)**: Builds the full cross-script control-flow graph before emitting thin `pk_*.rpy` scripts, supporting vertical-slice filtering (`--scripts`), menu grouping, conditional choices, `Gosub`/`Return`, parent labels, and profile-based patches.
- **Zero-Coupling Runtime Core (`runtime/game/`)**: 8 modular engine components (`engine/nani_*.rpy`) + out-of-the-box functional UI template (`nani_screens.rpy`, preserving any existing host `screens.rpy`) + `adapter/game_adapter.rpy` extension hooks (`nani_register_ui_handler`, `nani_register_custom_cmd`, `nani_custom_dialogue`).
- **Game Profiles (`profiles/`)**: Keep per-game entry points, variables, aliases, character scales, and custom adapters cleanly outside the core wheel.
- **Automated Verification (`tests/`)**: Includes 35+ unit/reference tests, automated start-to-ending SDK route runner (`tests/run_sdk.py route`), and real save → mutate → rollback → reload roundtrip tests (`tests/run_sdk.py roundtrip`).
- **Dual-Runtime Unity QA Bridge (`qa_bridge/`)**: Supports both **IL2CPP (BepInEx 6, `.NET 6`)** and **Mono (BepInEx 5/6, `.NET 4.7.2`)** via a shared reflection core (`FrameCapture.cs` + `HttpServer.cs` + `NaninovelBridge.cs`).

## Repository Layout

```text
N2R4A/
├── AGENT.md                      # AI Agent autonomous porting & visual QA handbook (EN, default)
├── AGENT.zh-CN.md                # AI Agent handbook (Simplified Chinese)
├── README.md                     # Project overview (EN, default)
├── README.zh-CN.md               # Project overview (Simplified Chinese)
├── pyproject.toml                # Python package & `n2r4a` CLI entry point (wheel bundles CLI + runtime)
├── project.example.json          # Generic target game configuration template
├── n2r4a/                        # Python CLI & core toolchain package
│   ├── cli.py                    # Unified CLI: init / probe / export / port / audit / lint / qa
│   ├── config.py                 # project.json & profile loader (paths relative to config file)
│   ├── probe/                    # Unity/Naninovel inspector (IL2CPP/Mono, Addressables, bundles)
│   ├── exporters/                # events, layers, printers, unity_assets, videos, resources (Addressables + ResourceManager)
│   ├── transpiler/               # Global-graph compiler, flow/command emitters & portkit
│   ├── audit/                    # Recursive static auditor, gap scanner, isolated Ren'Py lint
│   └── qa/                       # Bridge client, SDK event capture, high-risk sampler & diff engine
├── runtime/                      # Reusable Ren'Py runtime template synced via `n2r4a init`
│   └── game/
│       ├── engine/               # 8 zero-coupling core engine modules
│       ├── adapter/              # Game-specific extension hook template
│       ├── data/actor_rules.json # Configurable runtime rules & defaults
│       ├── nani_screens.rpy      # Functional default UI template (skipped if host has screens.rpy)
│       └── debug_bridge.rpy      # Ren'Py live state export & QA bridge
├── profiles/                     # Placeholder profile template only (no game-specific adapters distributed)
├── qa_bridge/                    # Unity BepInEx plugin sources (shared + il2cpp + mono)
├── tests/                        # Unit tests, reference comparator, SDK route & save-roundtrip runners
└── docs/                         # On-demand reference playbooks (EN + zh-CN)
    ├── naninovel_semantics.md
    ├── visual_diff_playbook.md
    └── known_pitfalls.md
```

## Quick Start

```bash
# 1. Install N2R4A CLI (editable mode; full export requires UnityPy, Pillow, ffmpeg & ffprobe)
pip install -e ".[unity]"

# 2. Copy project.example.json, set paths (relative to config) and export.entry_script, then init
n2r4a init  --config path/to/project.json --json
n2r4a probe --config path/to/project.json --json

# 3. Export scripts/labels & assets (use --scripts for events only, or --all for all categories)
n2r4a export --config path/to/project.json --all --json

# 4. Vertical-slice first: port 1-2 representative chapters -> audit -> lint -> align
n2r4a port  --config path/to/project.json --scripts Chapter1,Chapter2 --json
n2r4a audit --config path/to/project.json --json
n2r4a lint  --config path/to/project.json --json

# 5. After passing the slice promotion gate, scale up to full-project porting & batch cleanup
n2r4a port  --config path/to/project.json --json
n2r4a audit --config path/to/project.json --gaps --json
n2r4a audit --config path/to/project.json --json
n2r4a lint  --config path/to/project.json --json

# 6. Automated SDK verification (save/rollback roundtrip & full route traversal)
python -m unittest discover -s tests
python -X utf8 tests/run_sdk.py roundtrip --config path/to/project.json
python -X utf8 tests/run_sdk.py route     --config path/to/project.json

# 7. Dual-engine visual & state QA (add --event E0012 to replay Ren'Py via SDK test)
n2r4a qa sample --config path/to/project.json --count 15 --json
n2r4a qa diff   --config path/to/project.json --script Chapter1 --line 120 --event E0078 --waiting-dialogue --out qa_out --json
n2r4a qa report --config path/to/project.json --input qa_out --out qa_out/report.md --json
```

## Recommended Porting Workflow & Human Sign-Off

N2R4A follows a **Vertical Slice First** methodology (detailed in [AGENT.md](AGENT.md)):
1. **Static Analysis**: Probe the Unity build and scan all commands, custom UIs, and transitions.
2. **Representative Small Sample**: Select 1–2 feature-dense chapters, tailor `profile.json` / `actor_rules.json` / `game_adapter.rpy` (and any missing generic semantics in `engine/`), and align the slice cleanly via `n2r4a lint` + `n2r4a qa diff`.
3. **Slice Promotion Gate**: Scale up to full-project porting only after the slice passes `lint` (`clean: true`), has zero runtime warnings, no structural visual defects, and passes save/rollback roundtrip checks.
4. **Full-Scale Porting & Agent Long-Tail Cleanup**: Port all remaining chapters, batch-resolve static/runtime exceptions, run automated SDK route tests, and sample high-risk visual checkpoints.
5. **Human Final Verification & Stop Decision**: N2R4A targets **end-to-end playability and high-fidelity staging parity**, not 100% pixel-exact identity with Unity (particles, bespoke shaders, and TextMeshPro kerning are approximated). **Final visual verification and the decision to stop tuning / accept cross-engine differences must always be made by the human developer.**

## License

Released under the [MIT License](LICENSE) — Copyright (c) 2026 MightZero. This license covers the N2R4A toolchain source code only and does not include any third-party game assets or scripts.

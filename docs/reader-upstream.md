# AD Schematic Reader

**Languages:** [English](README.en.md) · 简体中文

[![Skill](https://img.shields.io/badge/skill-1-00a6a6?style=flat-square)](skill/ad-schematic-reader/)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white&style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4?logo=windows&logoColor=white&style=flat-square)](skill/ad-schematic-reader/runtime/)
[![License](https://img.shields.io/badge/license-GPL--3.0-orange?style=flat-square)](https://www.gnu.org/licenses/gpl-3.0.html)

面向 AI Agent 的 Altium 原理图连接关系读取与审查辅助 Skill。项目处理可验证的结构化事实：图纸、器件、引脚、网络、连接关系、BOM 和文本注释，并提供悬空／疑似断头线报告及人工电源复核清单；不依赖 Altium Designer GUI，也不自动推断电路功能或安全性。

## 上游与二次开发说明

本项目是基于上游项目进行的二次开发，不是原始项目的官方版本。

- 上游项目：[`Tansuo2021/ADtoKeil`](https://github.com/Tansuo2021/ADtoKeil)
- 上游作者/维护者：GitHub 用户 `Tansuo2021`
- 参考的原始 Skill：`altium-schematic-reader`
- 本项目二次开发者：`Chsier`

本项目在参考上游原理图读取实现的基础上，围绕“精准、鲁棒、脚本式、可验证”重新组织了运行时和 Skill 接口，增加或固化了以下能力：

- 固定的 JSON CLI/Runtime 协议；
- Windows 单文件 Runtime EXE；
- `inspect -> snapshot -> verify -> query` 的证据流程；
- 快照哈希和过期检查；
- `connected`、`partial`、`unknown`、`unconnected` 等状态门禁；
- 面向 Agent 的结构化证据输出和参考文档；
- 逻辑位号去重 BOM、GBK／UTF-8 图纸注释、悬空引脚与疑似断头线报告；
- 不自动判定电路正确性的功率／电源人工复核清单；
- 可选 ngspice 工况仿真，保存独立 deck、模型依赖哈希、日志及收敛／超时诊断。

## 目录

```text
skill/ad-schematic-reader/       可直接提供给 Agent 使用的 Skill
skill/ad-schematic-reader/runtime/ Windows Runtime EXE 和 manifest
src/ad_schematic_reader/          Python 源码和 JSON Runtime
tests/                            单元测试与工程集成测试
build_agent_exe.py                Runtime EXE 构建脚本
```

## 使用 Runtime

```powershell
$runtime = "skill\ad-schematic-reader\runtime\ad-schematic-reader-agent.exe"

& $runtime inspect <project-or-sheet> --pretty
& $runtime snapshot <project-or-sheet> --out <snapshot-dir> --pretty
& $runtime verify <snapshot-dir> --pretty
& $runtime summary <snapshot-dir> --pretty
& $runtime report <snapshot-dir> --pretty
& $runtime simulate <review-deck> --out <simulation-output> --ngspice <ngspice.exe> --timeout 120 --pretty
```

正常使用不需要 Python、`pip`、`uv`、Altium Designer 或 GUI 自动化。只有 `simulate` 需要额外安装 ngspice，并提供独立审核过的 SPICE deck、模型和激励；它不会从 Altium 快照猜测仿真网表。仿真 `pass` 不代表硬件设计通过。详细命令、JSON Schema、证据门禁和 Runtime 打包说明见 [`skill/ad-schematic-reader/SKILL.md`](skill/ad-schematic-reader/SKILL.md)。

## 开发与验证

```powershell
uv sync
uv run python -m unittest discover -s tests -v
uv run python build_agent_exe.py
```

Runtime 生成后，应使用 Skill 中的 `manifest`、`inspect`、`snapshot` 和 `verify` 流程进行验证。任何无法确认的连接都必须保留诊断状态，不得按同名网络或电路常识补全。

## 许可证与第三方组件

### 本项目许可证

本项目自有代码以及源自上游项目的衍生部分，按 **GNU General Public License v3.0 (GPLv3)** 发布。

本项目是 [`Tansuo2021/ADtoKeil`](https://github.com/Tansuo2021/ADtoKeil) 的二次开发版本：

- 上游作者/维护者：GitHub 用户 `Tansuo2021`；
- 本项目二次开发者：`Chsier`；
- 上游来源及修改范围见[上游与二次开发说明](#上游与二次开发说明)；
- 上游仓库的 `LICENSE` 文件正文为 GPLv3，本项目按该许可证处理上游衍生代码；
- 上游 README 中的其他许可证表述不作为本项目的许可证依据。

发布本项目或其修改版本时，应保留上游版权和许可证信息，明确修改内容，并按照 GPLv3 提供相应的源代码和许可证条款。本项目按现状提供，不提供任何明示或默示担保。完整条款见 [GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.html)。

本节 GPLv3 声明不重新许可任何第三方组件；第三方组件继续适用其各自的许可证。

### `altium-monkey`

本项目固定依赖并在 Windows Runtime EXE 中打包了 [`altium-monkey`](https://github.com/wavenumber-eng/altium_monkey) `2026.8.11.post1`。

`altium-monkey` 是独立的第三方组件，按 **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)** 发布，不被本项目的 GPLv3 声明重新许可。发布包含 Runtime EXE 的版本时，应同时保留该组件的许可证和版权信息，并提供本项目源代码、构建脚本以及 `altium-monkey` 源码的可获取地址。

如果将 Runtime 的功能通过网络服务提供给其他用户，还需要遵守 AGPL 对网络交互场景的相应要求。详见 [GNU AGPLv3](https://www.gnu.org/licenses/agpl-3.0.html)。

### `olefile`

文本注释提取使用 `olefile==0.47`。该独立第三方组件采用 BSD 许可证，并包含其上游 PIL 许可声明；完整版权与许可文本随 Skill 附于 `references/olefile-LICENSE.txt`。

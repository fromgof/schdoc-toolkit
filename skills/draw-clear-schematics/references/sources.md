# 开源来源与采用记录

检索／复核日期：2026-12-19。以下链接用于查阅官方项目、文档和许可证；实际使用时应以安装版本的许可文件与命令帮助为准。

## 直接吸收方法的开源技能

- **Matthew-Laplace/schematic-readability** — MIT。面向 Agent 的原理图可读性方法。采用完整可视包络、连接签名、文本清单、端点检查、斜线统计、渲染复核和像素掩码的思想；本技能脚本为独立精简实现，未复制其代码、项目阈值或资源。  
  https://github.com/Matthew-Laplace/schematic-readability

## 绘图和 EDA 后端

- **SchemDraw** — MIT；Python 电路示意图绘制，支持 SVG/PNG。作为本技能默认的小型／中型示意原理图后端。  
  项目：https://github.com/cdelker/schemdraw  
  文档：https://schemdraw.readthedocs.io/

- **CircuiTikZ** — 论文级矢量电路绘图。需要 TeX 环境；许可证按实际发行版中的 LPPL／GPL 声明复核。  
  https://github.com/circuitikz/circuitikz

- **KiCad** — 用于可编辑生产原理图、符号库、ERC 和 SVG 导出。官方符号库采用 CC-BY-SA 4.0 并带电子设计使用例外；再分发符号库集合时必须保留许可和署名。  
  项目：https://www.kicad.org/  
  CLI 文档：https://docs.kicad.org/  
  符号库：https://gitlab.com/kicad/libraries/kicad-symbols

- **SKiDL** — MIT；用 Python 描述电路连接、执行 ERC，并与 KiCad 工作流衔接。自动布局仍需人工复核，版本能力以所用发行版文档为准。  
  项目：https://github.com/devbisme/skidl  
  文档：https://devbisme.github.io/skidl/

## 仅作选项或方法参考，不打包资源

- **NicklasVraa/Draw-io-ECE** — draw.io 电气／电子形状库。项目许可说明除 GPL 外包含不得用于机器学习开发／训练的额外声明，因此本技能不复制、不再分发其 XML 或形状；用户如自行采用，应先评估该限制。  
  https://github.com/NicklasVraa/Draw-io-ECE

- **Mermaid、Graphviz、D2** — 适合功能框图、流程和依赖自动布局，不作为元件级电气连接或 ERC 证据。  
  https://github.com/mermaid-js/mermaid  
  https://github.com/terrastruct/d2  
  https://graphviz.org/

## 许可边界

本技能只包含原创说明、通用 JSON 示例、独立脚本和一个调用 SchemDraw API 的简单 RC 示例。没有捆绑第三方符号库、draw.io XML、TeX 宏包或大型开源脚本。依赖由使用者在合适环境中自行安装；若以后加入复制的第三方代码、符号或形状，必须同时加入对应版权通知、许可证和必要的修改说明。

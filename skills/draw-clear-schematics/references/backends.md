# 绘图后端与开源资源

## 选择原则

先区分“沟通连接关系的示意图”和“可进入制造流程的 EDA 设计”。后端必须服从交付物，不要为了使用某个库而牺牲源文件、网络信息或可编辑性。

| 后端 | 适用任务 | 优点 | 必须注意的限制 | 许可／再分发 |
| --- | --- | --- | --- | --- |
| SchemDraw | 小型／中型代码驱动电气示意图、教学图、报告插图 | Python API，标准无源器件、半导体、IC 和连接线，SVG/PNG 输出；本技能附带 RC 示例 | 不替代 EDA 网络表、ERC、封装或仿真；复杂布局仍需人工调整 | MIT；安装包及文档以其发行版为准 |
| CircuiTikZ | 论文、书籍和精细矢量电路图 | TeX 生态、矢量排版和数学标注能力强 | 需要 TeX 与 CircuiTikZ 宏包；编译成功不代表连接正确 | 按实际发行版中的 LPPL／GPL 声明复核 |
| KiCad | 真实设计、层次原理图、ERC、可编辑生产图纸、符号库复用 | EDA 数据模型和 CLI，能衔接 PCB 与制造流程 | ERC 也查不出所有拓扑、额定值或安全问题；仍需设计评审 | 应用程序与符号库分别遵守其许可；官方符号库为 CC-BY-SA 4.0 并带电子设计使用例外，再分发库时保留署名与许可 |
| SKiDL | 参数化电路、代码即网络连接、生成网表和 KiCad 文件 | Python 描述连接并执行电气规则检查，支持 KiCad 6–10 原理图／SVG 工作流（以所用版本文档为准） | 自动布局仍需视觉复核；库、ERC 和输出能力随版本变化 | MIT |
| draw.io 图形库 | 人工拖放维护的教学图、方框图 | GUI 易编辑，第三方 ECE 形状较多 | 图形连接不等于电气网络；第三方库可能有额外使用限制 | `NicklasVraa/Draw-io-ECE` 除 GPL 声明外还有“不用于机器学习开发／训练”的额外声明；本技能不打包、不复制其 XML 或形状 |
| Mermaid／Graphviz／D2 | 功能框图、流程和依赖关系 | 文本驱动、自动布局、维护方便 | 不具备标准电路引脚和 ERC 语义，不能冒充电气原理图 | 分别检查所用版本和插件许可 |

## 推荐工作流

### SchemDraw：默认示意原理图

1. 先写连接契约，再按信号流放置器件。
2. 运行 `assets/examples/rc_schemdraw.py`，确认环境能生成 SVG。
3. 将关键器件名、值和端子名作为 SVG 审计的 `--expect-text`。
4. 同时输出高分辨率 PNG，进行全图和局部视觉复核。
5. 保存 Python 源文件、SVG 和 PNG；不要把脚本当作电气验证结果。

随附示例在 SVG 输出时显式使用 SchemDraw 的 SVG 后端并设置 `config.text = "text"`，保留可搜索的 `<text>`／`<tspan>` 标签；PNG 输出使用白底。若使用路径文字模式，文字可不依赖接收方字体而稳定显示，但不能通过文本节点验收，必须另行人工读图。文本模式则应检查接收方字体和实际渲染。

可用 `python scripts/probe_backends.py` 检测依赖。缺失时在用户允许的项目环境或隔离环境中安装，不修改全局环境。

### KiCad：生产设计

优先编辑项目原有 `.kicad_sch`、符号库和设计规则。CLI 可用时，按所用 KiCad 版本帮助调整参数：

```bash
kicad-cli sch erc --exit-code-violations path/to/design.kicad_sch
kicad-cli sch export svg --output path/to/output path/to/design.kicad_sch
kicad-cli sym export svg --output path/to/output path/to/symbols.kicad_sym
```

ERC 零违规不等于设计正确。另行检查引脚映射、额定值、热、绝缘、封装、可制造性和测试要求。引用或再分发官方／第三方符号库时保留其许可和署名，不要把库许可证误当作生成图纸的许可证。

### SKiDL：参数化与网络优先

先让代码中的部件引脚和网络与连接契约一致，再生成网表或 KiCad 文件。对生成的原理图运行 ERC 和视觉复核；不得仅凭脚本运行无异常就宣称布局清晰或电路合理。

### ngspice：独立的仿真伴随流程

ngspice 不负责绘图，也不替代 KiCad ERC。它用于从连接契约生成可执行网表，验证工作点、阈值、启动、故障和恢复。使用 `scripts/ngspice_runner.py` 保存日志并筛查收敛，用 `assets/examples/rc_ngspice.cir` 验证工具链；详细规则见 [ngspice.md](ngspice.md)。功能等效模型和厂家模型必须分级标注，仿真收敛不等于硬件正确。

### 自绘 SVG／matplotlib：受控后备

仅在上述后端不适用时使用。定义统一的引脚坐标、线宽、字体、连接点和图层规则；每个图形端点必须能追溯到连接契约中的 `instance/pin/net`。SVG 审计只能做文本和几何筛查，不能证明两个图形对象在电气上相连。

## 本技能吸收的开源方法

`Matthew-Laplace/schematic-readability` 是 MIT 许可的原理图可读性 Agent skill。吸收其完整可视包络、外观修改前后连接签名、文本清单、端点到引脚检查、斜线统计、最终渲染复核和像素掩码思想。本技能自行实现精简脚本，没有复制其项目专用阈值或整套脚本；若以后复制代码，必须保留 MIT 许可和版权通知。

详细链接与采用边界见 [sources.md](sources.md)。
